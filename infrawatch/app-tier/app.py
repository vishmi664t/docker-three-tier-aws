"""InfraWatch app tier: Flask JSON API, served by gunicorn on port 4000."""
import json
import logging
import socket

import pymysql
from flask import Flask, jsonify, request

import collector
import config
import db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("infrawatch")

app = Flask(__name__)
HOSTNAME = socket.gethostname()

METRICS = {"cpu_percent", "mem_percent", "disk_percent", "load_1"}
OPERATORS = {">", "<"}
SEVERITIES = {"info", "warning", "critical"}


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def err(message, code=400):
    return jsonify({"error": message}), code


@app.after_request
def add_headers(resp):
    # Lets the dashboard show WHICH app server answered: proof the load balancer is working.
    resp.headers["X-Served-By"] = HOSTNAME
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(pymysql.MySQLError)
def database_error(exc):
    log.error("database error: %s", exc)
    return err("database unavailable", 503)


# ---------------------------------------------------------------- health ---

@app.get("/health")
def health():
    """Shallow check used by the load balancer probe: is this process alive?"""
    return "This is the health check\n", 200, {"Content-Type": "text/plain"}


@app.get("/health/db")
def health_db():
    """Deep check for humans: can this VM reach the database?"""
    db.query("SELECT 1")
    return jsonify({"status": "ok", "served_by": HOSTNAME})


@app.get("/api/whoami")
def whoami():
    info = collector.get_info()
    return jsonify({"served_by": HOSTNAME, "ip": info["private_ip"], "zone": info["zone"],
                    "location": info["location"], "vm_size": info["vm_size"]})


# ----------------------------------------------------------------- fleet ---

def fleet():
    rows = db.query(
        """SELECT h.id, h.hostname, h.private_ip, h.zone, h.location, h.vm_size, h.os_info,
                  h.cpu_count, h.mem_total_mb, h.first_seen, h.last_seen,
                  m.cpu_percent, m.mem_percent, m.disk_percent, m.load_1,
                  m.process_count, m.uptime_seconds,
                  TIMESTAMPDIFF(SECOND, h.last_seen, UTC_TIMESTAMP()) AS age_seconds
           FROM hosts h
           LEFT JOIN metrics m ON m.id = (
               SELECT id FROM metrics WHERE host_id = h.id ORDER BY collected_at DESC LIMIT 1)
           ORDER BY h.hostname"""
    )
    for r in rows:
        r["online"] = r["age_seconds"] is not None and r["age_seconds"] <= config.HOST_ONLINE_SECONDS
        r["first_seen"] = iso(r["first_seen"])
        r["last_seen"] = iso(r["last_seen"])
    return rows


@app.get("/api/fleet")
def get_fleet():
    hosts = fleet()
    live = [h for h in hosts if h["online"] and h["cpu_percent"] is not None]

    def avg(key):
        return round(sum(h[key] for h in live) / len(live), 1) if live else None

    open_alerts = db.query("SELECT COUNT(*) AS n FROM alerts WHERE acknowledged=0")[0]["n"]
    return jsonify({
        "hosts": hosts,
        "summary": {
            "hosts_total": len(hosts),
            "hosts_online": sum(1 for h in hosts if h["online"]),
            "avg_cpu": avg("cpu_percent"),
            "avg_mem": avg("mem_percent"),
            "open_alerts": open_alerts,
        },
    })


def _avg(values):
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 2) if vals else None


def downsample(points, target=240):
    """Keep charts light: average neighbouring points down to about `target` points."""
    if len(points) <= target:
        return points
    step = -(-len(points) // target)  # ceiling division
    out = []
    for i in range(0, len(points), step):
        chunk = points[i:i + step]
        out.append({
            "t": chunk[-1]["t"],
            "cpu": _avg(p["cpu"] for p in chunk),
            "mem": _avg(p["mem"] for p in chunk),
            "disk": _avg(p["disk"] for p in chunk),
            "load": _avg(p["load"] for p in chunk),
        })
    return out


@app.get("/api/hosts/<int:host_id>/metrics")
def host_metrics(host_id):
    minutes = max(5, min(request.args.get("minutes", 60, type=int), 1440))
    rows = db.query(
        """SELECT collected_at, cpu_percent, mem_percent, disk_percent, load_1
           FROM metrics
           WHERE host_id=%s AND collected_at > UTC_TIMESTAMP() - INTERVAL %s MINUTE
           ORDER BY collected_at""",
        (host_id, minutes),
    )
    points = [{"t": iso(r["collected_at"]), "cpu": r["cpu_percent"], "mem": r["mem_percent"],
               "disk": r["disk_percent"], "load": r["load_1"]} for r in rows]
    return jsonify({"minutes": minutes, "points": downsample(points)})


@app.get("/api/hosts/<int:host_id>/processes")
def host_processes(host_id):
    rows = db.query("SELECT hostname, top_procs, last_seen FROM hosts WHERE id=%s", (host_id,))
    if not rows:
        return err("host not found", 404)
    try:
        procs = json.loads(rows[0]["top_procs"] or "[]")
    except ValueError:
        procs = []
    return jsonify({"hostname": rows[0]["hostname"], "as_of": iso(rows[0]["last_seen"]), "processes": procs})


# ---------------------------------------------------------------- alerts ---

@app.get("/api/alerts")
def list_alerts():
    only_open = request.args.get("status", "open") == "open"
    limit = max(1, min(request.args.get("limit", 30, type=int), 200))
    where = "WHERE a.acknowledged=0" if only_open else ""
    rows = db.query(
        f"""SELECT a.id, a.severity, a.message, a.metric_value, a.triggered_at, a.acknowledged, h.hostname
            FROM alerts a JOIN hosts h ON h.id = a.host_id
            {where}
            ORDER BY a.triggered_at DESC LIMIT %s""",
        (limit,),
    )
    for r in rows:
        r["triggered_at"] = iso(r["triggered_at"])
        r["acknowledged"] = bool(r["acknowledged"])
    return jsonify({"alerts": rows})


@app.post("/api/alerts/<int:alert_id>/ack")
def ack_alert(alert_id):
    db.execute("UPDATE alerts SET acknowledged=1 WHERE id=%s", (alert_id,))
    return jsonify({"ok": True})


@app.post("/api/alerts/ack-all")
def ack_all():
    _, count = db.execute("UPDATE alerts SET acknowledged=1 WHERE acknowledged=0")
    return jsonify({"ok": True, "acknowledged": count})


# ----------------------------------------------------------------- rules ---

@app.get("/api/rules")
def list_rules():
    rows = db.query("SELECT id, name, metric, operator, threshold, severity, enabled FROM alert_rules ORDER BY id")
    for r in rows:
        r["enabled"] = bool(r["enabled"])
    return jsonify({"rules": rows})


@app.post("/api/rules")
def add_rule():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()[:100]
    try:
        threshold = float(data.get("threshold"))
    except (TypeError, ValueError):
        return err("threshold must be a number")
    if not name:
        return err("name is required")
    if data.get("metric") not in METRICS:
        return err("metric must be one of: " + ", ".join(sorted(METRICS)))
    if data.get("operator") not in OPERATORS:
        return err("operator must be > or <")
    if data.get("severity") not in SEVERITIES:
        return err("severity must be info, warning or critical")
    try:
        rule_id, _ = db.execute(
            "INSERT INTO alert_rules (name, metric, operator, threshold, severity) VALUES (%s,%s,%s,%s,%s)",
            (name, data["metric"], data["operator"], threshold, data["severity"]),
        )
    except pymysql.err.IntegrityError:
        return err("a rule with this name already exists", 409)
    return jsonify({"ok": True, "id": rule_id}), 201


@app.patch("/api/rules/<int:rule_id>")
def toggle_rule(rule_id):
    data = request.get_json(silent=True) or {}
    db.execute("UPDATE alert_rules SET enabled=%s WHERE id=%s", (1 if data.get("enabled") else 0, rule_id))
    return jsonify({"ok": True})


@app.delete("/api/rules/<int:rule_id>")
def delete_rule(rule_id):
    db.execute("DELETE FROM alert_rules WHERE id=%s", (rule_id,))
    return jsonify({"ok": True})


# Start the collector once per worker process (gunicorn runs a single worker, see the service file).
collector.start()

if __name__ == "__main__":  # local development: python app.py
    app.run(host="0.0.0.0", port=4000)
