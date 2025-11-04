from dataclasses import replace
from itertools import permutations
from random import Random
from unittest import TestCase

from can_rta.analysis import analyze, suggest
from can_rta.model import BIT, Bus, Frame, load_bus
from can_rta.simulation import sample, simulate
from tests.test_analysis import EXAMPLES


class ArbitrationTests(TestCase):
    def test_published_trace_including_second_instance(self):
        bus = load_bus(EXAMPLES / "davis.json")
        tx = list(simulate(bus, 7000 * bus.bitrate))
        self.assertEqual("".join(t.frame.name for t in tx), "ABCABAC")
        self.assertEqual(tx[-1].response, 3500 * bus.bitrate)
        self.assertEqual(tx[-1].response, analyze(bus)[2].response)
        self.assertGreater(tx[-1].response, tx[-1].frame.deadline)

    def test_non_preemption_tie_and_drain(self):
        # High queues mid-frame, Mid at completion. Low has a second job pending.
        bus = Bus(
            1000000,
            (
                Frame("High", 1, 0, 1000 * BIT, 500 * BIT, 20 * BIT),
                Frame("Mid", 2, 0, 1000 * BIT, 500 * BIT, 55 * BIT),
                Frame("Low", 3, 0, 55 * BIT, 500 * BIT),
            ),
        )
        tx = list(simulate(bus, 56 * BIT))
        self.assertEqual([t.frame.name for t in tx], ["Low", "High", "Mid", "Low"])
        self.assertEqual(tx[1].start, 55 * BIT)
        self.assertEqual(tx[1].response, 110 * BIT)
        self.assertEqual(tx[3].nominal, 55 * BIT)

    def test_reassignment_and_identical_traffic(self):
        bus = load_bus(EXAMPLES / "chassis.json")
        revised = suggest(bus)
        self.assertIsNotNone(revised)
        self.assertEqual(
            [f.can_id for f in bus.frames], [f.can_id for f in revised.frames]
        )
        self.assertEqual(bus.utilization, revised.utilization)
        window = bus.bitrate * 100000

        def events(b):
            return sorted(
                (t.frame.name, t.nominal, t.ready) for t in simulate(b, window, 42)
            )

        self.assertEqual(events(bus), events(revised))
        self.assertGreater(sample(bus, window, 10, 42)["TorqueLimit"].misses, 0)
        after = sample(revised, window, 10, 42)
        for b in analyze(revised):
            self.assertEqual(b.status, "PASS")
            s = after[b.frame.name]
            self.assertEqual(s.misses, 0)
            self.assertLessEqual(s.peak.response, b.response)

    def test_search_against_exhaustive_orders(self):
        rng = Random(21)
        for _ in range(30):
            frames = tuple(
                Frame(
                    f"F{i}",
                    i,
                    rng.randrange(9),
                    rng.randint(450, 900) * BIT,
                    rng.randint(200, 650) * BIT,
                    rng.randrange(50) * BIT,
                )
                for i in range(4)
            )

            def passes(order):
                assigned = tuple(replace(f, can_id=i) for i, f in enumerate(order))
                return all(b.status == "PASS" for b in analyze(Bus(1000000, assigned)))

            possible = any(passes(order) for order in permutations(frames))
            self.assertEqual(suggest(Bus(1000000, frames)) is not None, possible)

    def test_generated_jittered_traffic_stays_within_bounds(self):
        rng = Random(2026)
        for case in range(100):
            frames = tuple(
                Frame(
                    f"F{i}",
                    i,
                    rng.randrange(9),
                    rng.randint(450, 1400) * BIT,
                    1000 * BIT,
                    rng.randrange(400) * BIT,
                )
                for i in range(4)
            )
            bus = Bus(500000, frames)
            samples = sample(bus, 15000 * BIT, 3, case)
            for b in analyze(bus):
                self.assertIsNotNone(b.response)
                self.assertLessEqual(
                    samples[b.frame.name].peak.response, b.response, (case, b)
                )

    def test_chassis_timeline(self):
        bus = load_bus(EXAMPLES / "chassis.json")
        for matrix, expected in ((bus, (1085, 1275)), (suggest(bus), (585, 775))):
            tx = next(t for t in simulate(matrix, 1) if t.frame.name == "TorqueLimit")
            self.assertEqual(
                (tx.start, tx.finish), tuple(t * matrix.bitrate for t in expected)
            )
