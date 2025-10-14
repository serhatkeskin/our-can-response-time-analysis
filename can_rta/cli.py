"""Analyze a CAN matrix, replay releases and check a proposed ID assignment."""

import argparse
import json
from pathlib import Path

from .analysis import analyze, suggest
from .model import Bus, load_bus
from .simulation import sample


def evaluate(bus: Bus, duration_us: int, trials: int, seed: int) -> list[dict]:
    samples = sample(bus, duration_us * bus.bitrate, trials, seed)

    def us(ticks):
        return None if ticks is None else ticks / bus.bitrate

    rows = []
    for b in analyze(bus):
        f = b.frame
        s = samples[f.name]
        peak = s.peak
        # The aligned run includes every source even for very short windows.
        assert peak is not None
        check = "UNCHECKED"
        if b.response is not None:
            check = "BREACH" if peak.response > b.response else "OK"
        rows.append(
            {
                "name": f.name,
                "can_id": f"0x{f.can_id:03X}",
                "tx_us": us(f.cost),
                "blocking_us": us(b.blocking),
                "busy_us": us(b.busy),
                "instances": b.instances,
                "worst_q": b.worst_q,
                "bound_us": us(b.response),
                "deadline_us": us(f.deadline),
                "slack_us": us(f.deadline - b.response)
                if b.response is not None
                else None,
                "status": b.status,
                "reason": b.reason,
                "frames": s.count,
                "misses": s.misses,
                "observed_us": us(peak.response),
                "peak": {
                    "seed": s.peak_seed,
                    "nominal_us": us(peak.nominal),
                    "ready_us": us(peak.ready),
                    "start_us": us(peak.start),
                    "finish_us": us(peak.finish),
                },
                "validation": check,
            }
        )
    return rows


def report(bus: Bus, duration_us: int, trials: int, seed: int) -> dict:
    current = evaluate(bus, duration_us, trials, seed)
    failed = any(r["status"] != "PASS" for r in current)
    proposed = suggest(bus) if failed else None
    revised = evaluate(proposed, duration_us, trials, seed) if proposed else []
    previous = {r["name"]: r["can_id"] for r in current}
    changes = {
        r["name"]: [previous[r["name"]], r["can_id"]]
        for r in revised
        if previous[r["name"]] != r["can_id"]
    }
    breached = any(r["validation"] == "BREACH" for r in current + revised)
    return {
        "bitrate": bus.bitrate,
        "utilization": float(bus.utilization),
        "duration_us": duration_us,
        "random_trials": trials,
        "seed": seed,
        "current": current,
        "changes": changes,
        "proposed": revised,
        "exit_code": 3 if breached else int(failed),
    }


def table(rows):
    def number(x):
        return "-" if x is None else f"{x:.3f}".rstrip("0").rstrip(".")

    data = [
        (
            "ID",
            "Frame",
            "Tx",
            "Block",
            "Bound",
            "Deadline",
            "Slack",
            "Peak",
            "Late/total",
            "RTA",
            "Check",
        )
    ]
    for r in rows:
        data.append(
            (
                r["can_id"],
                r["name"],
                number(r["tx_us"]),
                number(r["blocking_us"]),
                number(r["bound_us"]),
                number(r["deadline_us"]),
                number(r["slack_us"]),
                number(r["observed_us"]),
                f"{r['misses']}/{r['frames']}",
                r["status"],
                r["validation"],
            )
        )
    widths = [max(map(len, col)) for col in zip(*data, strict=True)]
    for row in data:
        print(
            "  ".join(
                v.ljust(w) if i < 2 else v.rjust(w)
                for i, (v, w) in enumerate(zip(row, widths, strict=True))
            )
        )
    for r in rows:
        if r["reason"]:
            print(f"  {r['name']} — {r['reason']}")


def display(result):
    print(
        f"Classical CAN   {result['bitrate']} bit/s   load {result['utilization']:.2%}   times in µs"
    )
    print(
        f"Window {result['duration_us']} µs   1 aligned + {result['random_trials']} random runs   seed {result['seed']}"
    )
    print("\nCurrent IDs")
    table(result["current"])
    if result["proposed"]:
        print("\nProposed IDs")
        for name, (old, new) in result["changes"].items():
            print(f"  {name}  {old} -> {new}")
        print()
        table(result["proposed"])
    elif result["exit_code"] == 1:
        print("\nNo passing assignment found within the existing ID pool.")
    if result["exit_code"] == 3:
        print(
            "\nBound violation detected. Discard these results and inspect the JSON peak trace."
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path, help="bus definition in JSON")
    parser.add_argument(
        "--duration-us",
        type=int,
        default=100000,
        help="nominal release window per run (default 100000)",
    )
    parser.add_argument(
        "--trials",
        type=int,
        default=10,
        help="random runs after aligned replay (default 10)",
    )
    parser.add_argument(
        "--seed", type=int, default=42, help="first random seed (default 42)"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit machine-readable results with peak timing",
    )
    args = parser.parse_args(argv)
    if args.duration_us <= 0 or args.trials < 0:
        parser.error("duration must be positive and trials nonnegative")
    try:
        bus = load_bus(args.matrix)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    result = report(bus, args.duration_us, args.trials, args.seed)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        display(result)
    return result["exit_code"]
