"""Probe partner endpoints and keep a rolling window of samples per partner."""

import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field


@dataclass
class Sample:
    ok: bool
    latency_ms: float
    detail: str = ""


@dataclass
class PartnerHealth:
    partner_id: str
    name: str
    url: str
    timeout_ms: int
    window_size: int
    samples: deque = field(default=None)
    consecutive_failures: int = 0

    def __post_init__(self):
        if self.samples is None:
            self.samples = deque(maxlen=self.window_size)

    def record(self, sample: Sample) -> None:
        self.samples.append(sample)
        if sample.ok:
            self.consecutive_failures = 0
        else:
            self.consecutive_failures += 1

    @property
    def sample_count(self) -> int:
        return len(self.samples)

    @property
    def error_rate(self) -> float:
        if not self.samples:
            return 0.0
        failures = sum(1 for s in self.samples if not s.ok)
        return failures / len(self.samples)

    def p95_latency_ms(self):
        """p95 over successful probes only; None until we have any successes."""
        latencies = sorted(s.latency_ms for s in self.samples if s.ok)
        if not latencies:
            return None
        idx = max(0, int(len(latencies) * 0.95 + 0.5) - 1)
        return latencies[idx]

    def successful_sample_count(self) -> int:
        return sum(1 for s in self.samples if s.ok)


def probe(partner: PartnerHealth) -> Sample:
    """Fire one request at the partner endpoint and time it."""
    req = urllib.request.Request(
        partner.url,
        headers={"User-Agent": "partner-health-monitor/1.0"},
    )
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=partner.timeout_ms / 1000.0) as resp:
            resp.read()
            latency_ms = (time.monotonic() - start) * 1000.0
            if 200 <= resp.status < 300:
                return Sample(ok=True, latency_ms=latency_ms, detail=f"HTTP {resp.status}")
            return Sample(ok=False, latency_ms=latency_ms, detail=f"HTTP {resp.status}")
    except urllib.error.HTTPError as exc:
        latency_ms = (time.monotonic() - start) * 1000.0
        return Sample(ok=False, latency_ms=latency_ms, detail=f"HTTP {exc.code}")
    except Exception as exc:
        latency_ms = (time.monotonic() - start) * 1000.0
        return Sample(ok=False, latency_ms=latency_ms, detail=type(exc).__name__)


def build_partners(config: dict) -> list:
    window_size = config.get("window_size", 20)
    return [
        PartnerHealth(
            partner_id=p["id"],
            name=p.get("name", p["id"]),
            url=p["url"],
            timeout_ms=p.get("timeout_ms", 2000),
            window_size=window_size,
        )
        for p in config["partners"]
    ]
