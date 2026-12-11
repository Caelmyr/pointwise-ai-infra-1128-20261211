import io
import struct
import unittest
import wave

from baytape.audio.service import raw
from baytape.capture.contracts import Strip
from baytape.window.contracts import WindowError
from baytape.window.service import assemble, describe, preview_levels, request


class TestWindow(unittest.TestCase):
    def pcm(self, excerpt):
        with wave.open(io.BytesIO(raw(excerpt['wav'])), 'rb') as stream:
            count = stream.getnframes()
            return struct.unpack(f'<{count}h', stream.readframes(count))

    def test_exact_frame_extent_under_signed_offset(self):
        blocks = (Strip(12, (77, 80, -5, 5, 40, 41)),)
        product = assemble(blocks, -6, [1, 3], 2, [])
        self.assertEqual(product['positions'], [1, 2])
        self.assertEqual(self.pcm(product), (-5, 5, 40, 41))

    def test_gap_occupies_station_slot_but_real_silent_audio_does_not(self):
        blocks = (Strip(8, (0, 0)), Strip(12, (91, -2)))
        product = assemble(blocks, 3, [7, 10], 2, [])
        self.assertEqual(self.pcm(product), (0, 0, 0, 0, 91, -2))
        self.assertEqual(product['holes'], [8])
        self.assertEqual(describe(product)['source_seconds'], 2)

    def test_wave_bytes_do_not_depend_on_fragment_boundaries(self):
        wide = (Strip(4, (1, 2, 3, 4, 5, 6)),)
        split = (Strip(4, (1, 2)), Strip(6, (3, 4)), Strip(8, (5, 6)))
        self.assertEqual(assemble(wide, 0, [2, 5], 2, []), assemble(split, 0, [2, 5], 2, []))

    def test_preview_levels_keep_full_clipped_extent(self):
        report = preview_levels((Strip(4, (8, 10, -5, -12)),), 5, [8, 10], 2)
        self.assertEqual(report['frame_bounds'], [6, 10])
        self.assertEqual(report['levels'], [{'second': 8, 'low': -12, 'high': -5},
                                            {'second': 9, 'status': 'absent'}])

    def test_request_bounds_cover_time_and_frame_budgets(self):
        self.assertEqual(request((0, 120), 2).frames, 240)
        for bounds, rate in [([0, 121], 2), ([0, 120], 48000), ([5, 5], 2), ([1, 2], 0), ([1], 2)]:
            with self.subTest(bounds=bounds, rate=rate), self.assertRaises(WindowError):
                request(bounds, rate)

    def test_rejects_unbound_station_frame_coordinates(self):
        with self.assertRaisesRegex(ValueError, 'no observations'):
            assemble((), None, [10, 11], 2, [])

    def test_requested_area_can_exclude_all_capture(self):
        blocks = (Strip(-20, (-1, 0)), Strip(8, (4, 5)))
        product = assemble(blocks, 0, [-2, 0], 2, [])
        self.assertEqual(product['holes'], [-2, -1])
        self.assertEqual(self.pcm(product), (0, 0, 0, 0))
