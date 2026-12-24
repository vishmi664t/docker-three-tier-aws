(() => {
  "use strict";

  const REFRESH_MS = 10000;
  const $ = (sel) => document.querySelector(sel);
  const state = { hostId: null, minutes: 60, timer: null, failures: 0 };
  let chartA = null;
  let chartB = null;

  // Anything that came from the database is escaped before it touches innerHTML.
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // ------------------------------------------------------------------ API --
  async function api(path, options = {}) {
    const res = await fetch("/api" + path, {
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      ...options,
    });
    const web = res.headers.get("X-Web-Node");
    const app = res.headers.get("X-Served-By");
    if (web) $("#webNode").textContent = web;
    if (app) $("#appNode").textContent = app;

    let body = null;
    try { body = await res.json(); } catch (_) { /* non-JSON error page */ }
    if (!res.ok) throw new Error((body && body.error) || "HTTP " + res.status);
    return body;
  }

  // -------------------------------------------------------------- helpers --
  const pct = (v) => (v === null || v === undefined ? "—" : v.toFixed(0) + "%");

  function level(v, warn = 70, crit = 90) {
    if (v >= crit) return "crit";
    if (v >= warn) return "warn";
    return "";
  }

  function meter(v) {
    if (v === null || v === undefined) return '<span class="meter">—</span>';
    const w = Math.max(0, Math.min(100, v));
    return `<span class="meter"><span class="bar"><i class="${level(v)}" style="width:${w}%"></i></span><span>${v.toFixed(0)}%</span></span>`;
  }

  function uptime(sec) {
    if (!sec && sec !== 0) return "—";
    const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
    if (d) return `${d}d ${h}h`;
    if (h) return `${h}h ${m}m`;
    return `${m}m`;
  }

  function ago(iso) {
    if (!iso) return "—";
    const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
    if (s < 60) return s + "s ago";
    if (s < 3600) return Math.round(s / 60) + "m ago";
    if (s < 86400) return Math.round(s / 3600) + "h ago";
    return Math.round(s / 86400) + "d ago";
  }

  const hhmm = (iso) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

  function showBanner(message) {
    const b = $("#banner");
    b.textContent = message;
    b.classList.toggle("hidden", !message);
  }

  // --------------------------------------------------------------- render --
  function renderSummary(s) {
    $("#kHosts").textContent = `${s.hosts_online} / ${s.hosts_total}`;
    const cpu = $("#kCpu"), mem = $("#kMem"), al = $("#kAlerts");
    cpu.textContent = pct(s.avg_cpu);
    mem.textContent = pct(s.avg_mem);
    al.textContent = s.open_alerts;
    cpu.className = "value " + (s.avg_cpu == null ? "" : level(s.avg_cpu));
    mem.className = "value " + (s.avg_mem == null ? "" : level(s.avg_mem, 75, 90));
    al.className = "value " + (s.open_alerts > 0 ? "warn" : "");
  }

  function renderFleet(hosts) {
    const body = $("#fleetBody");
    if (!hosts.length) {
      body.innerHTML = '<tr><td colspan="9" class="empty">Waiting for the first metrics… the collector reports every 15 seconds.</td></tr>';
      return;
    }
    body.innerHTML = hosts.map((h) => {
      const classes = [h.online ? "" : "offline", h.id === state.hostId ? "selected" : ""].join(" ").trim();
      const zone = h.zone ? "Zone " + esc(h.zone) : "—";
      return `<tr data-id="${h.id}" tabindex="0" class="${classes}" title="${esc(h.vm_size || h.os_info || "")}">
        <td><span class="dot ${h.online ? "" : "off"}"></span><span class="mono">${esc(h.hostname)}</span></td>
        <td>${zone}</td>
        <td class="mono">${esc(h.private_ip)}</td>
        <td>${meter(h.cpu_percent)}</td>
        <td>${meter(h.mem_percent)}</td>
        <td>${meter(h.disk_percent)}</td>
        <td>${h.load_1 == null ? "—" : h.load_1.toFixed(2)}</td>
        <td>${uptime(h.uptime_seconds)}</td>
        <td>${h.online ? ago(h.last_seen) : "offline · " + ago(h.last_seen)}</td>
      </tr>`;
    }).join("");
  }

  function renderProcesses(data) {
    $("#procHost").textContent = data.hostname + " · " + ago(data.as_of);
    const rows = data.processes || [];
    $("#procBody").innerHTML = rows.length
      ? rows.map((p) => `<tr><td class="mono">${p.pid}</td><td class="mono">${esc(p.name)}</td><td>${esc(p.user)}</td><td class="num">${p.cpu.toFixed(1)}</td><td class="num">${p.mem.toFixed(1)}</td></tr>`).join("")
      : '<tr><td colspan="5" class="empty">No data yet</td></tr>';
  }

  function renderAlerts(alerts) {
    const ul = $("#alertList");
    if (!alerts.length) {
      ul.innerHTML = '<li class="empty">No open alerts</li>';
      return;
    }
    ul.innerHTML = alerts.map((a) => `<li class="${esc(a.severity)}">
      <div><span class="badge ${esc(a.severity)}">${esc(a.severity)}</span>
        <span class="msg">${esc(a.message)}</span>
        <time>${ago(a.triggered_at)}</time></div>
      <button class="btn ghost small" data-ack="${a.id}" type="button">Ack</button>
    </li>`).join("");
  }

  function renderRules(rules) {
    $("#ruleBody").innerHTML = rules.map((r) => `<tr>
      <td>${esc(r.name)}</td>
      <td class="mono">${esc(r.metric)} ${esc(r.operator)} ${r.threshold}</td>
      <td><span class="badge ${esc(r.severity)}">${esc(r.severity)}</span></td>
      <td><input type="checkbox" data-toggle="${r.id}" ${r.enabled ? "checked" : ""} aria-label="Enable ${esc(r.name)}"></td>
      <td class="num"><button class="btn danger small" data-del="${r.id}" type="button">Delete</button></td>
    </tr>`).join("");
  }

  // --------------------------------------------------------------- charts --
  const chartsAvailable = () => typeof window.Chart !== "undefined";

  function chartOptions(rightAxisLabel) {
    const grid = { color: "rgba(139,155,176,.15)" };
    const ticks = { color: "#8b9bb0", maxTicksLimit: 7 };
    const scales = {
      x: { grid, ticks },
      y: { min: 0, max: 100, grid, ticks: { color: "#8b9bb0", callback: (v) => v + "%" } },
    };
    if (rightAxisLabel) {
      scales.y1 = { position: "right", min: 0, grid: { drawOnChartArea: false }, ticks: { color: "#8b9bb0" },
                    title: { display: true, text: rightAxisLabel, color: "#8b9bb0" } };
    }
    return {
      animation: false, responsive: true, maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { labels: { color: "#e6edf3", boxWidth: 12 } } },
      elements: { point: { radius: 0 }, line: { borderWidth: 2, tension: 0.25 } },
      scales,
    };
  }

  function fallbackCharts() {
    for (const id of ["chartA", "chartB"]) {
      const holder = document.getElementById(id).parentElement;
      if (!holder.querySelector(".nochart")) {
        holder.insertAdjacentHTML("beforeend",
          '<div class="nochart">Charts could not load (the Chart.js library is blocked or offline).<br>All tables still work.</div>');
      }
    }
  }

  function updateCharts(points) {
    if (!chartsAvailable()) { fallbackCharts(); return; }
    const labels = points.map((p) => hhmm(p.t));
    if (!chartA) {
      chartA = new Chart($("#chartA"), {
        type: "line",
        data: { labels, datasets: [
          { label: "CPU %", data: [], borderColor: "#4cc9f0", backgroundColor: "rgba(76,201,240,.12)", fill: true },
          { label: "Memory %", data: [], borderColor: "#c084fc" },
        ] },
        options: chartOptions(),
      });
      chartB = new Chart($("#chartB"), {
        type: "line",
        data: { labels, datasets: [
          { label: "Disk %", data: [], borderColor: "#f0b429" },
          { label: "Load avg", data: [], borderColor: "#3fb950", yAxisID: "y1" },
        ] },
        options: chartOptions("load"),
      });
    }
    chartA.data.labels = labels;
    chartA.data.datasets[0].data = points.map((p) => p.cpu);
    chartA.data.datasets[1].data = points.map((p) => p.mem);
    chartB.data.labels = labels;
    chartB.data.datasets[0].data = points.map((p) => p.disk);
    chartB.data.datasets[1].data = points.map((p) => p.load);
    chartA.update();
    chartB.update();
  }

  // -------------------------------------------------------------- refresh --
  async function loadHostDetail(hosts) {
    if (!hosts.length) { updateCharts([]); return; }
    if (!hosts.some((h) => h.id === state.hostId)) {
      state.hostId = (hosts.find((h) => h.online) || hosts[0]).id;
      renderFleet(hosts);
    }
    const host = hosts.find((h) => h.id === state.hostId);
    const label = host.hostname + (host.zone ? " · Zone " + host.zone : "");
    $("#chartHost").textContent = label;
    $("#chartHost2").textContent = label;

    const [metrics, procs] = await Promise.all([
      api(`/hosts/${state.hostId}/metrics?minutes=${state.minutes}`),
      api(`/hosts/${state.hostId}/processes`),
    ]);
    updateCharts(metrics.points);
    renderProcesses(procs);
  }

  async function refresh() {
    try {
      const [fleet, alerts, rules] = await Promise.all([api("/fleet"), api("/alerts?status=open"), api("/rules")]);
      renderSummary(fleet.summary);
      renderFleet(fleet.hosts);
      renderAlerts(alerts.alerts);
      renderRules(rules.rules);
      await loadHostDetail(fleet.hosts);
      state.failures = 0;
      showBanner("");
      $("#live").textContent = "● live";
      $("#live").classList.remove("stale");
    } catch (e) {
      state.failures += 1;
      showBanner("Cannot reach the API: " + e.message + " — retrying every " + REFRESH_MS / 1000 + " s");
      $("#live").textContent = "● disconnected";
      $("#live").classList.add("stale");
    }
  }

  // --------------------------------------------------------------- events --
  function selectHost(row) {
    if (!row) return;
    state.hostId = Number(row.dataset.id);
    document.querySelectorAll("#fleetBody tr").forEach((r) => r.classList.toggle("selected", r === row));
    refresh();
  }

  $("#fleetBody").addEventListener("click", (e) => selectHost(e.target.closest("tr[data-id]")));
  $("#fleetBody").addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectHost(e.target.closest("tr[data-id]")); }
  });

  $("#range").addEventListener("change", (e) => { state.minutes = Number(e.target.value); refresh(); });

  $("#alertList").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-ack]");
    if (!btn) return;
    btn.disabled = true;
    try { await api(`/alerts/${btn.dataset.ack}/ack`, { method: "POST" }); } catch (err) { showBanner(err.message); }
    refresh();
  });

  $("#ackAll").addEventListener("click", async () => {
    try { await api("/alerts/ack-all", { method: "POST" }); } catch (err) { showBanner(err.message); }
    refresh();
  });

  $("#ruleBody").addEventListener("click", async (e) => {
    const del = e.target.closest("[data-del]");
    if (!del) return;
    if (!confirm("Delete this rule?")) return;
    try { await api(`/rules/${del.dataset.del}`, { method: "DELETE" }); } catch (err) { showBanner(err.message); }
    refresh();
  });

  $("#ruleBody").addEventListener("change", async (e) => {
    const t = e.target.closest("[data-toggle]");
    if (!t) return;
    try {
      await api(`/rules/${t.dataset.toggle}`, { method: "PATCH", body: JSON.stringify({ enabled: t.checked }) });
    } catch (err) { showBanner(err.message); }
    refresh();
  });

  $("#ruleForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      name: $("#rName").value.trim(),
      metric: $("#rMetric").value,
      operator: $("#rOp").value,
      threshold: $("#rThreshold").value,
      severity: $("#rSeverity").value,
    };
    try {
      await api("/rules", { method: "POST", body: JSON.stringify(payload) });
      $("#ruleForm").reset();
      showBanner("");
    } catch (err) {
      showBanner("Could not add rule: " + err.message);
    }
    refresh();
  });

  // ---------------------------------------------------------------- start --
  refresh();
  state.timer = setInterval(refresh, REFRESH_MS);
})();
