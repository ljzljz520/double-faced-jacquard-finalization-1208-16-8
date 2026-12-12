import random
import unittest

from jacquard import InspectionConsole, ConsoleViewer, FRONT, BACK
from jacquard.samples import generate_sample_set
from jacquard.interleave import interleave_schedule
from jacquard.protocol import encode_frame, StreamFramer


def baseline_record(spec):
    console = InspectionConsole()
    console.feed(FRONT, spec.front_stream)
    console.feed(BACK, spec.back_stream)
    return {
        side: {
            "grid": console.grid(side, spec.nrows),
            "seal_weft": console.seal_weft(side),
            "junction": console.junction_wefts(side),
            "events": [(e.kind, e.weft) for e in console.events
                       if e.side == side],
        }
        for side in (FRONT, BACK)
    }


class AcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.specs = generate_sample_set(24)

    def test_01_baseline_full_reads(self):
        """Step one: read each side whole and record pattern + sealing."""
        for spec in self.specs:
            record = baseline_record(spec)
            for side, pattern, end_weft in (
                    (FRONT, spec.front_pattern, spec.front_end_weft),
                    (BACK, spec.back_pattern, spec.back_end_weft)):
                self.assertEqual(record[side]["grid"],
                                 [bytes(row) for row in pattern])
                self.assertEqual(record[side]["seal_weft"], end_weft)
                self.assertEqual(record[side]["junction"],
                                 spec.junction_wefts)
                kinds = [kind for kind, _ in record[side]["events"]]
                self.assertEqual(kinds.count("seal"), 1)
                seal_events = [w for kind, w in record[side]["events"]
                               if kind == "seal"]
                self.assertEqual(seal_events, [end_weft])

    def test_02_arbitrary_byte_cut_interleave(self):
        """Step two: cut both streams at arbitrary bytes and interleave.

        Only the side whose frame fields are fully assembled may seal, and
        every cell/event must still match the whole-read baseline.
        """
        rng = random.Random(99)
        for spec in self.specs:
            base = baseline_record(spec)
            console = InspectionConsole()
            schedule = interleave_schedule(
                spec.front_stream, spec.back_stream, spec.seal_order, rng)

            seal_snapshot = {FRONT: False, BACK: False}
            observed_seal_order = []
            for side, chunk in schedule:
                before = {s: console.is_sealed(s) for s in (FRONT, BACK)}
                events = console.feed(side, chunk)
                for event in events:
                    if event.kind == "seal":
                        observed_seal_order.append(event.side)
                after = {s: console.is_sealed(s) for s in (FRONT, BACK)}
                # The other channel must never change seal state.
                other = BACK if side == FRONT else FRONT
                self.assertEqual(before[other], after[other])
                if after[side] and not before[side]:
                    self.assertFalse(seal_snapshot[side])
                    seal_snapshot[side] = True

            self.assertEqual(tuple(observed_seal_order), spec.seal_order)
            for side in (FRONT, BACK):
                self.assertTrue(console.is_sealed(side))
                self.assertEqual(console.grid(side, spec.nrows),
                                 base[side]["grid"])
                self.assertEqual(console.seal_weft(side),
                                 base[side]["seal_weft"])
                self.assertEqual(console.junction_wefts(side),
                                 base[side]["junction"])
            self.assertEqual(len(console.seal_events()), 2)

    def test_03_replayed_confirmation_fires_once(self):
        rng = random.Random(7)
        for spec in self.specs:
            console = InspectionConsole()
            for side, chunk in interleave_schedule(
                    spec.front_stream, spec.back_stream,
                    spec.seal_order, rng):
                console.feed(side, chunk)
            for side in (FRONT, BACK):
                view = console.side_view(side)
                self.assertEqual(view.seal_count, 1)
                if spec.replay_side == side:
                    self.assertEqual(view.duplicate_end_count, 1)
                    self.assertEqual(view.duplicate_ack_count, 1)
                else:
                    self.assertEqual(view.duplicate_end_count, 0)
            self.assertEqual(len(console.seal_events()), 2)

    def test_04_sealed_front_never_patterns_open_back(self):
        spec = self.specs[0]
        console = InspectionConsole()
        # Finish only the front side.
        console.feed(FRONT, spec.front_stream)
        self.assertTrue(console.is_sealed(FRONT))
        self.assertFalse(console.is_sealed(BACK))

        viewer = ConsoleViewer(console)
        self.assertEqual(viewer.view_side(FRONT).rows.keys().__len__(),
                         spec.nrows)
        self.assertEqual(viewer.view_side(BACK).rows, {})
        back_view = viewer.view_side(BACK)
        self.assertFalse(back_view.sealed)
        self.assertEqual(back_view.finished_rows, 0)
        self.assertEqual(console.grid(BACK, spec.nrows),
                         [b""] * spec.nrows)

        # Feeding front bytes again cannot leak into the back channel.
        console.feed(FRONT, encode_frame(123, b"leak", end=True))
        self.assertEqual(console.side_view(BACK).rows, {})
        self.assertFalse(console.is_sealed(BACK))

    def test_05_shared_buffer_implementation_fails(self):
        """A deliberately broken framer that reuses one buffer across
        channels must produce wrong grids; the real console must not."""
        class SharedBufferFramer(StreamFramer):
            shared = bytearray()

            def feed(self, data):
                self._buf = SharedBufferFramer.shared
                return super().feed(data)

        bad_front = SharedBufferFramer()
        bad_back = SharedBufferFramer()
        spec = self.specs[1]
        rng = random.Random(3)
        schedule = interleave_schedule(
            spec.front_stream, spec.back_stream, spec.seal_order, rng)
        bad_grid = {FRONT: {}, BACK: {}}
        for side, chunk in schedule:
            framer = bad_front if side == FRONT else bad_back
            for frame in framer.feed(chunk):
                if frame.cells:
                    bad_grid[side][frame.weft] = frame.cells

        expected = {
            FRONT: dict(enumerate(spec.front_pattern)),
            BACK: dict(enumerate(spec.back_pattern)),
        }
        self.assertNotEqual(bad_grid, expected)

        good = InspectionConsole()
        for side, chunk in schedule:
            good.feed(side, chunk)
        self.assertEqual(good.grid(FRONT, spec.nrows),
                         [bytes(r) for r in spec.front_pattern])
        self.assertEqual(good.grid(BACK, spec.nrows),
                         [bytes(r) for r in spec.back_pattern])

    def test_06_junction_wefts_shared_positions_distinct(self):
        for spec in self.specs:
            console = InspectionConsole()
            console.feed(FRONT, spec.front_stream)
            console.feed(BACK, spec.back_stream)
            self.assertEqual(console.junction_wefts(FRONT),
                             console.junction_wefts(BACK))
            self.assertEqual(console.junction_wefts(FRONT),
                             spec.junction_wefts)
            self.assertNotEqual(spec.front_junction_positions,
                                spec.back_junction_positions)

    def test_07_corruption_is_contained_in_one_channel(self):
        spec = self.specs[2]
        console = InspectionConsole()
        garbage = b"\x00\x11\x22garbage"
        console.feed(FRONT, garbage + spec.front_stream)
        console.feed(BACK, spec.back_stream)
        self.assertGreaterEqual(
            console._channels[FRONT].framer.resyncs, 1)
        self.assertEqual(console._channels[BACK].framer.resyncs, 0)
        self.assertEqual(console.grid(BACK, spec.nrows),
                         [bytes(r) for r in spec.back_pattern])

    def test_08_viewer_flip_shows_isolated_sides(self):
        spec = self.specs[3]
        console = InspectionConsole()
        viewer = ConsoleViewer(console)
        console.feed(FRONT, spec.front_stream)
        self.assertEqual(viewer.flip(), BACK)
        self.assertFalse(viewer.view().sealed)
        self.assertEqual(viewer.flip(), FRONT)
        self.assertTrue(viewer.view().sealed)
        console.feed(BACK, spec.back_stream)
        self.assertEqual(viewer.flip(), BACK)
        self.assertTrue(viewer.view().sealed)
        lines = viewer.progress_lines()
        self.assertTrue(all("SEALED" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
