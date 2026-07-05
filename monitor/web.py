"""Live web dashboard: runs the monitor loop in a background thread and
serves a self-refreshing status page plus a JSON API on localhost."""

import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .alerts import AlertManager, evaluate
from .checker import build_partners, probe


class MonitorState:
    """Shared snapshot between the probe loop and the HTTP handlers."""

    def __init__(self):
        self._lock = threading.Lock()
        self._snapshot = {"cycle": 0, "partners": [], "alerts": []}
        self._alerts = []

    def update(self, cycle, partners, evaluations, new_alerts):
        now = datetime.now(timezone.utc).strftime("%H:%M:%S")
        for msg in new_alerts:
            self._alerts.append({"ts": now, "message": msg})
        self._alerts = self._alerts[-50:]
        partner_rows = []
        for partner, evaluation in zip(partners, evaluations):
            last = partner.samples[-1] if partner.samples else None
            p95 = partner.p95_latency_ms()
            partner_rows.append({
                "id": partner.partner_id,
                "name": partner.name,
                "url": partner.url,
                "severity": evaluation.severity,
                "reasons": evaluation.reasons,
                "last_ok": last.ok if last else None,
                "last_latency_ms": round(last.latency_ms, 1) if last else None,
                "last_detail": last.detail if last else "",
                "p95_ms": round(p95, 1) if p95 is not None else None,
                "error_rate": round(partner.error_rate, 3),
                "consecutive_failures": partner.consecutive_failures,
                "history": [
                    {"ok": s.ok, "latency_ms": round(s.latency_ms, 1)}
                    for s in partner.samples
                ],
            })
        with self._lock:
            self._snapshot = {
                "cycle": cycle,
                "updated": now,
                "partners": partner_rows,
                "alerts": list(reversed(self._alerts)),
            }

    def snapshot(self):
        with self._lock:
            return self._snapshot


def _probe_loop(config, interval, state, log):
    thresholds = config["thresholds"]
    partners = build_partners(config)
    alert_manager = AlertManager(reminder_every_cycles=config.get("reminder_every_cycles", 5))
    cycle = 0
    while True:
        cycle += 1
        evaluations = []
        new_alerts = []
        for partner in partners:
            partner.record(probe(partner))
            evaluation = evaluate(partner, thresholds)
            evaluations.append(evaluation)
            alert = alert_manager.process(partner.partner_id, partner.partner_id, evaluation)
            if alert:
                new_alerts.append(alert)
                log(f"🔔 {alert}")
        state.update(cycle, partners, evaluations, new_alerts)
        time.sleep(interval)


def make_handler(state):
    class DashboardHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api/status":
                body = json.dumps(state.snapshot()).encode()
                self._send(200, "application/json", body)
            elif self.path in ("/", "/index.html"):
                self._send(200, "text/html; charset=utf-8", DASHBOARD_HTML.encode())
            else:
                self._send(404, "text/plain", b"not found")

        def _send(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            pass

    return DashboardHandler


def serve(config, interval, port, log=print):
    state = MonitorState()
    thread = threading.Thread(
        target=_probe_loop, args=(config, interval, state, log), daemon=True
    )
    thread.start()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    log(f"dashboard on http://127.0.0.1:{port}  (probing every {interval}s)")
    server.serve_forever()


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Partner Health Monitor</title>
<style>
  :root {
    --surface: #fcfcfb; --surface-2: #f2f1ef; --border: #e3e2de;
    --text-1: #0b0b0b; --text-2: #52514e;
    --series-1: #2a78d6;
    --good: #0ca30c; --warning: #fab219; --critical: #d03b3b;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --surface: #1a1a19; --surface-2: #242422; --border: #3a3936;
      --text-1: #ffffff; --text-2: #c3c2b7;
      --series-1: #3987e5;
    }
  }
  * { box-sizing: border-box; margin: 0; }
  body {
    background: var(--surface); color: var(--text-1);
    font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
    padding: 24px; max-width: 1080px; margin: 0 auto;
  }
  h1 { font-size: 18px; font-weight: 650; }
  .sub { color: var(--text-2); font-size: 12.5px; margin-top: 2px; }
  .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
           gap: 12px; margin: 20px 0; }
  .tile { background: var(--surface-2); border: 1px solid var(--border);
          border-radius: 10px; padding: 12px 16px; }
  .tile .label { color: var(--text-2); font-size: 12px; }
  .tile .value { font-size: 26px; font-weight: 700; font-variant-numeric: tabular-nums; }
  table { width: 100%; border-collapse: collapse; margin-top: 8px; }
  th { text-align: left; color: var(--text-2); font-size: 12px; font-weight: 600;
       padding: 8px 10px; border-bottom: 1px solid var(--border); }
  td { padding: 10px; border-bottom: 1px solid var(--border);
       font-variant-numeric: tabular-nums; vertical-align: middle; }
  td.num, th.num { text-align: right; }
  .pid { font-weight: 600; }
  .purl { color: var(--text-2); font-size: 11.5px; }
  .badge { display: inline-flex; align-items: center; gap: 6px; font-weight: 650;
           font-size: 12.5px; }
  .badge .icon { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
  .OK .icon { background: var(--good); }
  .WARN .icon { background: var(--warning); border-radius: 2px; }
  .CRITICAL .icon { background: var(--critical); border-radius: 0;
                    clip-path: polygon(50% 0, 100% 100%, 0 100%); }
  .reasons { color: var(--text-2); font-size: 11.5px; max-width: 230px; }
  .fail { color: var(--critical); font-weight: 600; }
  h2 { font-size: 14px; font-weight: 650; margin: 28px 0 8px; }
  .feed { border: 1px solid var(--border); border-radius: 10px;
          background: var(--surface-2); max-height: 260px; overflow-y: auto; }
  .feed .row { display: flex; gap: 10px; padding: 8px 14px;
               border-bottom: 1px solid var(--border); font-size: 12.5px; }
  .feed .row:last-child { border-bottom: none; }
  .feed .ts { color: var(--text-2); white-space: nowrap; }
  .feed .empty { padding: 14px; color: var(--text-2); }
  .chip { font-weight: 700; }
  .chip.CRITICAL { color: var(--critical); }
  .chip.WARN { color: var(--warning); }
  .chip.RECOVERED { color: var(--good); }
  svg.spark { display: block; }
  #tooltip { position: fixed; pointer-events: none; background: var(--text-1);
             color: var(--surface); padding: 3px 8px; border-radius: 6px;
             font-size: 11.5px; display: none; z-index: 10; white-space: nowrap; }
  .tablewrap { overflow-x: auto; }
</style>
</head>
<body data-palette="#2a78d6">
<h1>Partner Latency &amp; Health Monitor</h1>
<div class="sub" id="meta">connecting&hellip;</div>

<div class="tiles" id="tiles"></div>

<div class="tablewrap">
<table>
  <thead>
    <tr>
      <th>Partner</th><th>State</th><th>Latency (last 20 probes)</th>
      <th class="num">Last</th><th class="num">p95</th>
      <th class="num">Err rate</th><th class="num">Consec fails</th><th>Why</th>
    </tr>
  </thead>
  <tbody id="rows"></tbody>
</table>
</div>

<h2>Alert history</h2>
<div class="feed" id="feed"><div class="empty">No alerts yet.</div></div>
<div id="tooltip"></div>

<script>
const SPARK_W = 160, SPARK_H = 34, PAD = 3;
const tooltip = document.getElementById('tooltip');

function esc(s) {
  return String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}

function sparkline(history) {
  const n = history.length;
  if (!n) return '<span class="purl">no data</span>';
  const lats = history.filter(s => s.ok).map(s => s.latency_ms);
  const max = Math.max(100, ...lats);
  const x = i => PAD + (n === 1 ? 0 : i * (SPARK_W - 2 * PAD) / (n - 1));
  const y = v => SPARK_H - PAD - (v / max) * (SPARK_H - 2 * PAD);
  let line = '', fails = '', hits = '';
  let seg = [];
  const flush = () => {
    if (seg.length > 1)
      line += `<polyline points="${seg.join(' ')}" fill="none" stroke="var(--series-1)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`;
    else if (seg.length === 1)
      line += `<circle cx="${seg[0].split(',')[0]}" cy="${seg[0].split(',')[1]}" r="2" fill="var(--series-1)"/>`;
    seg = [];
  };
  history.forEach((s, i) => {
    if (s.ok) {
      seg.push(`${x(i).toFixed(1)},${y(s.latency_ms).toFixed(1)}`);
    } else {
      flush();
      fails += `<rect x="${(x(i) - 2).toFixed(1)}" y="${SPARK_H - 6}" width="4" height="4" fill="var(--critical)"/>`;
    }
    const tip = s.ok ? `probe ${i + 1 - n}: ${s.latency_ms}ms` : `probe ${i + 1 - n}: FAILED`;
    hits += `<rect x="${(x(i) - (SPARK_W / n) / 2).toFixed(1)}" y="0" width="${(SPARK_W / n).toFixed(1)}" height="${SPARK_H}" fill="transparent" data-tip="${esc(tip)}"/>`;
  });
  flush();
  return `<svg class="spark" width="${SPARK_W}" height="${SPARK_H}" role="img" aria-label="latency history">${line}${fails}${hits}</svg>`;
}

function badge(sev) {
  return `<span class="badge ${sev}"><span class="icon"></span>${sev}</span>`;
}

function render(data) {
  document.getElementById('meta').textContent =
    `cycle ${data.cycle} · updated ${data.updated} UTC · auto-refreshes every 2s`;

  const counts = {OK: 0, WARN: 0, CRITICAL: 0};
  data.partners.forEach(p => counts[p.severity]++);
  document.getElementById('tiles').innerHTML = [
    ['Partners', data.partners.length, 'var(--text-1)'],
    ['Healthy', counts.OK, 'var(--good)'],
    ['Warning', counts.WARN, counts.WARN ? 'var(--warning)' : 'var(--text-2)'],
    ['Critical', counts.CRITICAL, counts.CRITICAL ? 'var(--critical)' : 'var(--text-2)'],
  ].map(([label, value, color]) =>
    `<div class="tile"><div class="label">${label}</div><div class="value" style="color:${color}">${value}</div></div>`
  ).join('');

  document.getElementById('rows').innerHTML = data.partners.map(p => {
    const last = p.last_ok === null ? '-' :
      p.last_ok ? `${Math.round(p.last_latency_ms)}ms`
                : `<span class="fail">FAIL</span>`;
    return `<tr>
      <td><div class="pid">${esc(p.id)}</div><div class="purl">${esc(p.url)}</div></td>
      <td>${badge(p.severity)}</td>
      <td>${sparkline(p.history)}</td>
      <td class="num">${last}</td>
      <td class="num">${p.p95_ms === null ? '-' : Math.round(p.p95_ms) + 'ms'}</td>
      <td class="num">${Math.round(p.error_rate * 100)}%</td>
      <td class="num">${p.consecutive_failures}</td>
      <td class="reasons">${p.reasons.map(esc).join('; ') || '—'}</td>
    </tr>`;
  }).join('');

  const feed = document.getElementById('feed');
  if (data.alerts.length) {
    feed.innerHTML = data.alerts.map(a => {
      const kind = a.message.startsWith('RECOVERED') ? 'RECOVERED'
                 : a.message.startsWith('WARN') ? 'WARN' : 'CRITICAL';
      const rest = a.message.replace(/^(RECOVERED|CRITICAL|WARN)\\s*/, '');
      return `<div class="row"><span class="ts">${esc(a.ts)}</span><span class="chip ${kind}">${kind}</span><span>${esc(rest)}</span></div>`;
    }).join('');
  } else {
    feed.innerHTML = '<div class="empty">No alerts yet.</div>';
  }
}

document.body.addEventListener('mousemove', e => {
  const tip = e.target.closest('[data-tip]');
  if (tip) {
    tooltip.textContent = tip.dataset.tip;
    tooltip.style.display = 'block';
    tooltip.style.left = (e.clientX + 12) + 'px';
    tooltip.style.top = (e.clientY - 26) + 'px';
  } else {
    tooltip.style.display = 'none';
  }
});

async function tick() {
  try {
    const resp = await fetch('/api/status');
    render(await resp.json());
  } catch (err) {
    document.getElementById('meta').textContent = 'connection lost - retrying...';
  }
}
tick();
setInterval(tick, 2000);
</script>
</body>
</html>
"""
