import unittest

from jacquard import InspectionConsole, FRONT, BACK
from jacquard.samples import generate_sample_set
from jacquard.interleave import interleave_schedule
from jacquard.protocol import StreamFramer, encode_frame


class FramerUnitTests(unittest.TestCase):
    def test_magic_split_across_feeds(self):
        framer = StreamFramer()
        frame = encode_frame(7, b"abcdef")
        self.assertEqual(framer.feed(frame[:1]), [])
        self.assertEqual([f.weft for f in framer.feed(frame[1:])], [7])

    def test_magic_bytes_inside_payload(self):
        inner = encode_frame(3, b"\x4a\x51" + b"x" * 6)
        outer = encode_frame(9, b"top")
        framer = StreamFramer()
        parsed = framer.feed(inner + outer)
        self.assertEqual([f.weft for f in parsed], [3, 9])
        self.assertEqual(framer.resyncs, 0)

    def test_single_byte_delivery(self):
        framer = StreamFramer()
        frame = encode_frame(7, b"abcdef")
        got = []
        for byte in frame:
            got.extend(f.weft for f in framer.feed(bytes([byte])))
        self.assertEqual(got, [7])

    def test_garbage_prefix_is_resynced(self):
        framer = StreamFramer()
        frame = encode_frame(7, b"abcdef")
        parsed = framer.feed(b"\x00garbage" + frame)
        self.assertEqual([f.weft for f in parsed], [7])
        self.assertGreaterEqual(framer.resyncs, 1)


class StressTests(unittest.TestCase):
    def test_many_random_cut_seeds_match_baseline(self):
        specs = generate_sample_set(24)
        for seed in range(40):
            rng = __import__("random").Random(seed * 7919 + 13)
            for spec in specs:
                schedule = interleave_schedule(
                    spec.front_stream, spec.back_stream,
                    spec.seal_order, rng)
                console = InspectionConsole()
                seal_order = []
                for side, chunk in schedule:
                    for event in console.feed(side, chunk):
                        if event.kind == "seal":
                            seal_order.append(event.side)
                self.assertEqual(tuple(seal_order), spec.seal_order)
                self.assertEqual(
                    console.grid(FRONT, spec.nrows),
                    [bytes(r) for r in spec.front_pattern])
                self.assertEqual(
                    console.grid(BACK, spec.nrows),
                    [bytes(r) for r in spec.back_pattern])
                self.assertTrue(console.is_sealed(FRONT))
                self.assertTrue(console.is_sealed(BACK))


if __name__ == "__main__":
    unittest.main()
