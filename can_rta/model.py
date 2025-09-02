"""Classical CAN data frames. One second is bitrate * BIT ticks."""

from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
import re

BIT = 1_000_000


@dataclass(frozen=True)
class Frame:
    name: str
    can_id: int
    dlc: int
    period: int
    deadline: int
    jitter: int = 0

    def __post_init__(self):
        if not isinstance(self.name, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_.-]{0,47}", self.name
        ):
            raise ValueError(f"invalid frame name {self.name!r}")
        for key in ("can_id", "dlc", "period", "deadline", "jitter"):
            if type(getattr(self, key)) is not int:
                raise ValueError(f"{self.name} requires integer {key}")
        if not 0 <= self.can_id <= 0x7FF or not 0 <= self.dlc <= 8:
            raise ValueError(f"{self.name} requires an 11-bit ID and DLC 0..8")
        if not 0 <= self.jitter < self.period or self.deadline <= 0:
            raise ValueError(
                f"{self.name} requires 0 <= jitter < period and deadline > 0"
            )

    @property
    def cost(self) -> int:
        # 34 stuffable bits plus data, then 13 fixed bits including intermission.
        stuffable = 34 + 8 * self.dlc
        return (stuffable + (stuffable - 1) // 4 + 13) * BIT


@dataclass(frozen=True)
class Bus:
    bitrate: int
    frames: tuple[Frame, ...]

    def __post_init__(self):
        if type(self.bitrate) is not int or not 1 <= self.bitrate <= BIT:
            raise ValueError("bitrate must be an integer in 1..1000000")
        if not self.frames:
            raise ValueError("empty message set")
        for key in ("name", "can_id"):
            if len({getattr(f, key) for f in self.frames}) != len(self.frames):
                raise ValueError(f"duplicate {key}")
        object.__setattr__(
            self, "frames", tuple(sorted(self.frames, key=lambda f: f.can_id))
        )

    @property
    def utilization(self) -> Fraction:
        return sum((Fraction(f.cost, f.period) for f in self.frames), Fraction())


def parse_bus(bitrate, frames) -> Bus:
    if type(bitrate) is not int or not isinstance(frames, list):
        raise ValueError("expected integer bitrate and array of frames")

    def frame(name, can_id, dlc, period_us, deadline_us, jitter_us=0):
        if isinstance(can_id, str) and re.fullmatch(r"0[xX][0-9A-Fa-f]{1,3}", can_id):
            can_id = int(can_id, 16)
        times = period_us, deadline_us, jitter_us
        if any(type(t) is not int for t in times):
            raise ValueError(f"{name} requires integer microseconds")
        return Frame(name, can_id, dlc, *(t * bitrate for t in times))

    return Bus(bitrate, tuple(frame(**row) for row in frames))


def load_bus(path: Path) -> Bus:
    def unique_keys(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate JSON field")
        return result

    try:
        return parse_bus(
            **json.loads(
                path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys
            )
        )
    except TypeError as exc:
        raise ValueError(f"invalid bus schema ({exc})") from exc
