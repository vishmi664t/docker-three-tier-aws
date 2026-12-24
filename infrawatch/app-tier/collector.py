"""Background collector.

Every app-tier VM runs this thread. Each cycle it:
  1. registers/updates itself in `hosts` (with Azure zone, region and VM size from the metadata service),
  2. samples CPU / memory / disk / load with psutil and stores one row in `metrics`,
  3. saves its top processes,
  4. checks every enabled alert rule and raises alerts (with a cool-down so you don't get spammed).

That is why a VM Scale Set with 2 instances shows up as 2 hosts on the dashboard.
"""
import json
import logging
import os
import platform
import socket
import threading
import time
import urllib.request

import psutil

import config
import db

log = logging.getLogger("collector")

# Azure Instance Metadata Service (only reachable from inside an Azure VM)
IMDS_URL = "http://169.254.169.254/metadata/instance?api-version=2021-02-01"

_info = None
_info_lock = threading.Lock()
_started = False
_proc_cache = {}
_proc_lock = threading.Lock()


def _imds_compute():
    try:
        req = urllib.request.Request(IMDS_URL, headers={"Metadata": "true"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never go via a proxy
        with opener.open(req, timeout=1.5) as resp:
            return json.load(resp).get("compute", {})
    except Exception:
        return {}


def _private_ip():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))  # UDP connect: just picks the outgoing interface
        return sock.getsockname()[0]
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "unknown"
    finally:
        sock.close()


def get_info():
    """Static facts about this VM, computed once."""
    global _info
    with _info_lock:
        if _info is None:
            compute = _imds_compute()
            _info = {
                "hostname": socket.gethostname(),
                "private_ip": _private_ip(),
                "zone": compute.get("zone") or os.environ.get("HOST_ZONE", ""),
                "location": compute.get("location") or "",
                "vm_size": compute.get("vmSize") or "",
                "os_info": f"{platform.system()} {platform.release()}",
                "cpu_count": psutil.cpu_count() or 0,
                "mem_total_mb": int(psutil.virtual_memory().total / 1048576),
            }
        return _info


def sample():
    vm = psutil.virtual_memory()
    return {
        "cpu_percent": psutil.cpu_percent(interval=1),  # blocks 1s to measure real usage
        "mem_percent": vm.percent,
        "disk_percent": psutil.disk_usage("/").percent,
        "load_1": os.getloadavg()[0],
        "process_count": len(psutil.pids()),
        "uptime_seconds": int(time.time() - psutil.boot_time()),
    }


def top_processes(limit=8):
    """Top processes by CPU. Process objects are cached so cpu_percent() measures between cycles."""
    rows, alive = [], set()
    with _proc_lock:
        for p in psutil.process_iter():
            try:
                alive.add(p.pid)
                proc = _proc_cache.setdefault(p.pid, p)
                rows.append({
                    "pid": p.pid,
                    "name": proc.name(),
                    "user": proc.username(),
                    "cpu": round(proc.cpu_percent(None), 1),
                    "mem": round(proc.memory_percent(), 1),
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        for pid in list(_proc_cache):
            if pid not in alive:
                del _proc_cache[pid]
    rows.sort(key=lambda r: (r["cpu"], r["mem"]), reverse=True)
    return rows[:limit]


def upsert_host(info):
    db.execute(
        """INSERT INTO hosts (hostname, private_ip, zone, location, vm_size, os_info,
                              cpu_count, mem_total_mb, first_seen, last_seen)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,UTC_TIMESTAMP(),UTC_TIMESTAMP())
           ON DUPLICATE KEY UPDATE
             private_ip=VALUES(private_ip), zone=VALUES(zone), location=VALUES(location),
             vm_size=VALUES(vm_size), os_info=VALUES(os_info), cpu_count=VALUES(cpu_count),
             mem_total_mb=VALUES(mem_total_mb), last_seen=UTC_TIMESTAMP()""",
        (info["hostname"], info["private_ip"], info["zone"], info["location"], info["vm_size"],
         info["os_info"], info["cpu_count"], info["mem_total_mb"]),
    )
    return db.query("SELECT id FROM hosts WHERE hostname=%s", (info["hostname"],))[0]["id"]


def evaluate_rules(host_id, hostname, values):
    for rule in db.query("SELECT * FROM alert_rules WHERE enabled=1"):
        value = values.get(rule["metric"])
        if value is None:
            continue
        fired = value > rule["threshold"] if rule["operator"] == ">" else value < rule["threshold"]
        if not fired:
            continue
        recent = db.query(
            """SELECT id FROM alerts
               WHERE host_id=%s AND rule_id=%s
                 AND triggered_at > UTC_TIMESTAMP() - INTERVAL %s MINUTE LIMIT 1""",
            (host_id, rule["id"], config.ALERT_COOLDOWN_MIN),
        )
        if recent:
            continue
        message = (f'{rule["name"]}: {rule["metric"]} is {value:.1f} '
                   f'({rule["operator"]} {rule["threshold"]:g}) on {hostname}')
        db.execute(
            """INSERT INTO alerts (host_id, rule_id, severity, message, metric_value, triggered_at)
               VALUES (%s,%s,%s,%s,%s,UTC_TIMESTAMP())""",
            (host_id, rule["id"], rule["severity"], message[:255], value),
        )
        log.warning("ALERT %s", message)


def prune():
    db.execute("DELETE FROM metrics WHERE collected_at < UTC_TIMESTAMP() - INTERVAL %s HOUR",
               (config.RETENTION_HOURS,))
    db.execute("DELETE FROM hosts WHERE last_seen < UTC_TIMESTAMP() - INTERVAL 24 HOUR")


def _run():
    info = get_info()
    log.info("collector started on %s (zone=%r, ip=%s)", info["hostname"], info["zone"], info["private_ip"])
    top_processes()  # prime cpu_percent counters
    cycle = 0
    while True:
        try:
            host_id = upsert_host(info)
            values = sample()
            db.execute(
                """INSERT INTO metrics (host_id, collected_at, cpu_percent, mem_percent, disk_percent,
                                        load_1, process_count, uptime_seconds)
                   VALUES (%s,UTC_TIMESTAMP(),%s,%s,%s,%s,%s,%s)""",
                (host_id, values["cpu_percent"], values["mem_percent"], values["disk_percent"],
                 values["load_1"], values["process_count"], values["uptime_seconds"]),
            )
            db.execute("UPDATE hosts SET top_procs=%s WHERE id=%s", (json.dumps(top_processes()), host_id))
            evaluate_rules(host_id, info["hostname"], values)
            cycle += 1
            if cycle % 120 == 0:  # roughly every 30 minutes at the default interval
                prune()
        except Exception:
            log.exception("collector cycle failed (will retry)")
        time.sleep(config.COLLECT_INTERVAL)


def start():
    """Start the collector thread once per process."""
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_run, name="collector", daemon=True).start()
