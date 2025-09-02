"""Revised CAN response-time analysis for priority-queued transmitters."""

from dataclasses import dataclass, replace
from fractions import Fraction

from .model import BIT, Bus, Frame


@dataclass(frozen=True)
class Bound:
    frame: Frame
    blocking: int
    busy: int | None = None
    instances: int | None = None
    worst_q: int | None = None
    response: int | None = None
    reason: str | None = None

    @property
    def status(self) -> str:
        if self.response is None:
            return "UNKNOWN"
        return "PASS" if self.response <= self.frame.deadline else "MISS"


def arrivals(window: int, f: Frame) -> int:
    return (window + f.jitter + f.period - 1) // f.period


def bound(
    f: Frame, higher: tuple[Frame, ...], blocking: int, *, limit=100_000
) -> Bound:
    """Budget counts fixed-point evaluations across the entire priority level."""
    level = higher + (f,)
    if sum(Fraction(m.cost, m.period) for m in level) > 1:
        return Bound(f, blocking, reason="priority level overloaded")

    def solve(initial, base, sources, guard):
        nonlocal limit
        current = initial
        while limit > 0:
            limit -= 1
            updated = base + sum(arrivals(current + guard, m) * m.cost for m in sources)
            if updated == current:
                return current
            current = updated
        raise TimeoutError

    try:
        busy = solve(f.cost, blocking, level, 0)
        count = arrivals(busy, f)
        wait = blocking
        worst = -1
        worst_q = 0
        for q in range(count):
            base = blocking + q * f.cost
            # Include contenders arriving at the arbitration boundary.
            wait = solve(max(wait, base), base, higher, BIT)
            response = f.jitter + wait - q * f.period + f.cost
            if response > worst:
                worst, worst_q = response, q
        return Bound(f, blocking, busy, count, worst_q, worst)
    except TimeoutError:
        return Bound(f, blocking, reason="fixed-point budget exhausted")


def analyze(bus: Bus) -> tuple[Bound, ...]:
    frames = bus.frames
    return tuple(
        bound(f, frames[:i], max((m.cost for m in frames[i + 1 :]), default=0))
        for i, f in enumerate(frames)
    )


def suggest(bus: Bus) -> Bus | None:
    """Audsley's lowest-priority-first search over the existing ID pool."""
    if bus.utilization > 1:
        return None
    remaining = list(bus.frames)
    assigned = []
    blocking = 0
    for slot in reversed(bus.frames):
        # Prefer retaining the original ID, then try the least urgent ID first.
        for f in sorted(remaining, key=lambda m: (m.can_id != slot.can_id, -m.can_id)):
            higher = tuple(m for m in remaining if m != f)
            if bound(f, higher, blocking).status == "PASS":
                remaining.remove(f)
                assigned.append(replace(f, can_id=slot.can_id))
                blocking = max(blocking, f.cost)
                break
        else:
            return None
    candidate = Bus(bus.bitrate, tuple(assigned))
    return candidate if all(b.status == "PASS" for b in analyze(candidate)) else None
