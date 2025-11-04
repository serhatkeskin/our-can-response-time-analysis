from pathlib import Path
from unittest import TestCase

from can_rta.analysis import analyze, bound, suggest
from can_rta.model import BIT, Bus, Frame, load_bus, parse_bus

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class ResponseTests(TestCase):
    def test_davis_counterexample(self):
        bus = load_bus(EXAMPLES / "davis.json")
        a, b, c = analyze(bus)
        self.assertEqual(
            [x.response // bus.bitrate for x in (a, b, c)], [2000, 3000, 3500]
        )
        self.assertEqual((c.busy, c.instances, c.worst_q), (7000 * bus.bitrate, 2, 1))
        self.assertEqual(c.status, "MISS")
        self.assertIsNone(suggest(bus))

    def test_lengths_and_single_frame_jitter(self):
        f = Frame("Event", 0, 0, 100 * BIT, 60 * BIT, 5 * BIT)
        self.assertEqual(f.cost, 55 * BIT)
        self.assertEqual(Frame("Max", 2047, 8, 1, 1).cost, 135 * BIT)
        b = bound(f, (), 0)
        self.assertEqual((b.response, b.status), (60 * BIT, "PASS"))

    def test_boundary_arrival_and_longest_blocking(self):
        frames = tuple(
            Frame(f"F{i}", i, dlc, t * BIT, 1000 * BIT)
            for i, (dlc, t) in enumerate([(0, 190), (0, 1000), (8, 1000), (1, 1000)])
        )
        a, b, _, d = analyze(Bus(500000, frames[::-1]))
        self.assertEqual(a.blocking, 135 * BIT)
        self.assertEqual(b.response, (135 + 55 * 2 + 55) * BIT)
        self.assertEqual(d.blocking, 0)

    def test_interferer_jitter_brings_another_release_into_wait(self):
        f = Frame("Target", 1, 0, 1000 * BIT, 200 * BIT)
        hp = Frame("Fast", 0, 0, 100 * BIT, 120 * BIT, 48 * BIT)
        self.assertEqual(bound(f, (hp,), 0).response, 165 * BIT)

    def test_overload_and_budget_cannot_pass(self):
        f = Frame("Fast", 1, 8, 100 * BIT, 1000 * BIT)
        self.assertEqual(bound(f, (), 0).status, "UNKNOWN")
        self.assertIsNone(suggest(Bus(500000, (f,))))
        g = Frame("Slow", 2, 8, 1000 * BIT, 1000 * BIT)
        self.assertEqual(bound(g, (), 0, limit=1).status, "UNKNOWN")

    def test_invalid_inputs(self):
        row = {
            "name": "Test",
            "can_id": "0x1",
            "dlc": 1,
            "period_us": 500,
            "deadline_us": 400,
        }
        for override in (
            {"can_id": 2048},
            {"dlc": 9},
            {"dlc": True},
            {"period_us": 0},
            {"deadline_us": -1},
            {"jitter_us": 500},
            {"period_us": 1.5},
        ):
            with self.subTest(override=override), self.assertRaises(ValueError):
                parse_bus(500000, [row | override])
        for override in ({"name": "Other"}, {"can_id": 2}):
            with self.assertRaises(ValueError):
                parse_bus(500000, [row, row | override])

    def test_exact_saturation_and_one_tick_overload(self):
        exact = Frame("Full", 1, 0, 55 * BIT, 55 * BIT)
        self.assertEqual(bound(exact, (), 0).status, "PASS")
        above = Frame("Over", 1, 0, 55 * BIT - 1, 55 * BIT)
        self.assertEqual(bound(above, (), 0).reason, "priority level overloaded")

    def test_fractional_microseconds_do_not_round_into_a_pass(self):
        bus = parse_bus(
            333333,
            [
                {
                    "name": "Event",
                    "can_id": 0,
                    "dlc": 8,
                    "period_us": 500,
                    "deadline_us": 405,
                }
            ],
        )
        (result,) = analyze(bus)
        self.assertEqual(result.status, "MISS")
        self.assertEqual(result.response - result.frame.deadline, 135)
