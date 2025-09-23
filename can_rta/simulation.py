"""Non-preemptive event simulation, independent of the response-time equations."""

from dataclasses import dataclass
from heapq import heappop, heappush
from random import Random

from .model import Bus, Frame


@dataclass(frozen=True)
class Transmission:
    frame: Frame
    nominal: int
    ready: int
    start: int
    finish: int

    @property
    def response(self):
        return self.finish - self.nominal


@dataclass
class Sample:
    count: int = 0
    misses: int = 0
    peak: Transmission | None = None
    peak_seed: int | None = None


def simulate(bus: Bus, duration: int, seed: int | None = None):
    """Yield the complete trace for nominal events in [0, duration), in ticks.

    With no seed every source starts at zero with maximum jitter on its first
    instance and no delay thereafter. A seed randomizes phases and all delays.
    """
    if duration <= 0:
        raise ValueError("duration must be positive")
    random = {f: Random(f"{seed}/{f.name}") for f in bus.frames}
    future = []
    waiting = []

    def schedule(f, nominal):
        if nominal < duration:
            delay = (
                (f.jitter if nominal == 0 else 0)
                if seed is None
                else random[f].randint(0, f.jitter)
            )
            heappush(future, (nominal + delay, f.can_id, nominal, f))

    for f in bus.frames:
        schedule(f, 0 if seed is None else random[f].randrange(f.period))

    now = 0
    while future or waiting:
        if not waiting:
            now = max(now, future[0][0])
        # Every arrival up to and including completion enters this arbitration.
        while future and future[0][0] <= now:
            ready, can_id, nominal, f = heappop(future)
            heappush(waiting, (can_id, nominal, ready, f))
            schedule(f, nominal + f.period)
        _, nominal, ready, f = heappop(waiting)
        finish = now + f.cost
        yield Transmission(f, nominal, ready, now, finish)
        now = finish


def sample(bus: Bus, duration: int, trials: int, seed: int) -> dict[str, Sample]:
    results = {f.name: Sample() for f in bus.frames}
    for run in range(-1, trials):
        run_seed = None if run < 0 else seed + run
        for tx in simulate(bus, duration, run_seed):
            s = results[tx.frame.name]
            s.count += 1
            s.misses += tx.response > tx.frame.deadline
            if s.peak is None or tx.response > s.peak.response:
                s.peak = tx
                s.peak_seed = run_seed
    return results
