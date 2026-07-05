"""Threshold evaluation and alert de-duplication.

Alerting model: notify on state change (OK -> WARN/CRITICAL, severity change,
or recovery back to OK), then stay quiet while the state is unchanged except
for a periodic reminder every `reminder_every_cycles` evaluation cycles.
"""

from dataclasses import dataclass, field

OK = "OK"
WARN = "WARN"
CRITICAL = "CRITICAL"

_SEVERITY_ORDER = {OK: 0, WARN: 1, CRITICAL: 2}


@dataclass
class Evaluation:
    severity: str
    reasons: list


def evaluate(health, thresholds: dict) -> Evaluation:
    """Compute severity and human-readable reasons for one partner."""
    reasons = []
    severity = OK

    def bump(level, reason):
        nonlocal severity
        reasons.append(reason)
        if _SEVERITY_ORDER[level] > _SEVERITY_ORDER[severity]:
            severity = level

    consec = health.consecutive_failures
    if consec >= thresholds["consecutive_failures_critical"]:
        bump(CRITICAL, f"{consec} consecutive failed probes")

    if health.sample_count >= thresholds["min_samples_for_error_rate"]:
        rate = health.error_rate
        if rate >= thresholds["error_rate_critical"]:
            bump(CRITICAL, f"error rate {rate:.0%} over last {health.sample_count} probes")
        elif rate >= thresholds["error_rate_warn"]:
            bump(WARN, f"error rate {rate:.0%} over last {health.sample_count} probes")

    if health.successful_sample_count() >= thresholds["min_samples_for_latency"]:
        p95 = health.p95_latency_ms()
        if p95 is not None:
            if p95 >= thresholds["p95_critical_ms"]:
                bump(CRITICAL, f"p95 latency {p95:.0f}ms")
            elif p95 >= thresholds["p95_warn_ms"]:
                bump(WARN, f"p95 latency {p95:.0f}ms")

    return Evaluation(severity=severity, reasons=reasons)


@dataclass
class _PartnerAlertState:
    severity: str = OK
    cycles_in_state: int = 0


@dataclass
class AlertManager:
    reminder_every_cycles: int
    _states: dict = field(default_factory=dict)

    def process(self, partner_id: str, name: str, evaluation: Evaluation):
        """Return an alert message for this cycle, or None to stay quiet."""
        state = self._states.setdefault(partner_id, _PartnerAlertState())
        prev = state.severity

        if evaluation.severity != prev:
            state.severity = evaluation.severity
            state.cycles_in_state = 0
            if evaluation.severity == OK:
                return f"RECOVERED [{name}] back to OK (was {prev})"
            detail = "; ".join(evaluation.reasons)
            return f"{evaluation.severity} [{name}] {detail} (was {prev})"

        if evaluation.severity != OK:
            state.cycles_in_state += 1
            if state.cycles_in_state % self.reminder_every_cycles == 0:
                detail = "; ".join(evaluation.reasons)
                return f"{evaluation.severity} [{name}] still failing: {detail} (reminder)"

        return None
