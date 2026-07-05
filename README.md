# Partner Latency & Health Monitor

Internal ops tool for an ad exchange: continuously probes SSP/DSP partner
endpoints, tracks latency and error rates over a rolling window, and raises
de-duplicated alerts when a partner degrades — without spamming you every
cycle while it stays broken.

Pure Python standard library. No dependencies to install.

## How it works

- **Checker** (`monitor/checker.py`) — fires a timed HTTP probe at each
  partner endpoint every cycle and keeps a rolling window (default 20
  samples) per partner, plus a consecutive-failure counter.
- **Alerts** (`monitor/alerts.py`) — evaluates each partner against three
  thresholds and de-duplicates notifications:
  - **p95 latency** over successful probes (warn at 250ms, critical at 500ms)
  - **error rate** over the window (warn at 10%, critical at 25%, only once
    there are enough samples to be meaningful)
  - **consecutive failures** (critical at 3 in a row — catches hard-down
    partners fast, before the error-rate window fills)

  Alerting is notify-on-change: you get one alert when a partner enters
  WARN/CRITICAL, one when it recovers, and a reminder every 5 cycles while
  it stays bad. Nothing in between.
- **CLI** (`monitor/cli.py`) — `watch` mode for a continuous loop, `check`
  mode for a single cycle (cron-friendly; exit code 0/1/2 for OK/WARN/CRITICAL),
  and `serve` mode for the live web dashboard.
- **Dashboard** (`monitor/web.py`) — `serve` mode runs the same monitoring
  loop and hosts a self-refreshing status page on localhost: stat tiles,
  per-partner latency sparklines with failed probes marked, current state
  with reasons, and the alert history feed. Light and dark mode. JSON API
  at `/api/status`. Pure standard library — no Flask needed.

![Dashboard](docs/dashboard.png)

## Usage

```bash
# continuous monitoring using config/partners.json
python -m monitor watch

# ten fast cycles, e.g. for testing
python -m monitor watch --cycles 10 --interval 1

# single cycle for cron; exit code reflects worst partner state
python -m monitor check --quiet

# live web dashboard at http://127.0.0.1:8000
python -m monitor serve
```

## Trying it out with the mock partner server

The repo ships a mock server that simulates five realistic partner
behaviors so you can watch the alerting logic work end-to-end:

```bash
# terminal 1
python mock_partner_server.py --port 9100

# terminal 2 — either the terminal view...
python -m monitor watch --cycles 15 --interval 1

# ...or the web dashboard (then open http://127.0.0.1:8000)
python -m monitor serve --interval 1
```

The bundled `config/partners.json` points five partners at it:

| Partner | Behavior | Expected result |
| --- | --- | --- |
| `ssp-alpha-healthy` | ~30ms, 0% errors | silent |
| `ssp-beta-slowish` | ~90-100ms, under warn threshold | silent |
| `dsp-gamma-degraded` | ~450-700ms p95 | CRITICAL (p95 latency) |
| `ssp-delta-flaky` | ~30% error rate | CRITICAL (error rate, once enough samples) |
| `dsp-epsilon-down` | connection refused (port 9199) | CRITICAL (3 consecutive failures) |

## Configuration

Everything lives in `config/partners.json`: probe interval, window size,
thresholds, reminder cadence, and the partner list (id, name, url, timeout).
Point a partner entry at a real endpoint (e.g. a partner's bid endpoint with
a minimal no-bid test payload) to monitor it for real.

## Roadmap

- **Persisted state for cron mode** — JSON-file persistence for the rolling
  window and alert state so `check` mode keeps history across separate cron
  invocations (today each invocation starts fresh).
- **Alert sinks** — Slack webhook / email instead of stdout.
- **Per-partner thresholds** — override the global thresholds for partners
  with different SLAs.
