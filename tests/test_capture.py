import unittest

from baytape.capture.contracts import CaptureError
from baytape.capture.service import coverage, insert, markers, register, strip


class TestCapture(unittest.TestCase):
    def test_negative_aligned_start_preserves_exact_ticks(self):
        rows = []
        self.assertTrue(insert(rows, {'start': -4, 'samples': [32767, -32768]}, 2))
        self.assertEqual(coverage(rows, 2), [[-2, -1]])

    def test_duplicate_retransmission_does_not_change_source(self):
        rows = []
        payload = {'start': 4, 'samples': [3, 1]}
        insert(rows, payload, 2)
        self.assertFalse(insert(rows, payload, 2))
        self.assertEqual(len(rows), 1)

    def test_overlap_rolls_back_both_neighbor_shapes(self):
        rows = []
        insert(rows, {'start': 6, 'samples': [1, 2, 3, 4]}, 2)
        for start, samples in [(4, [3, 3, 3, 3]), (8, [2, 1])]:
            with self.subTest(start=start), self.assertRaisesRegex(CaptureError, 'overlaps'):
                insert(rows, {'start': start, 'samples': samples}, 2)
        self.assertEqual(coverage(rows, 2), [[3, 5]])

    def test_coverage_merges_adjacent_not_absent_seconds(self):
        rows = []
        for start in (8, 2, 0):
            insert(rows, {'start': start, 'samples': [1, -1]}, 2)
        self.assertEqual(coverage(rows, 2), [[0, 2], [4, 5]])

    def test_rejects_bad_pcm_and_fractional_strips(self):
        for value in (True, 32768, -32769, 1.4):
            with self.subTest(value=value), self.assertRaises(CaptureError):
                strip({'start': 0, 'samples': [value]})
        for start, samples in [(1, [1, 2]), (4, [1])]:
            with self.assertRaisesRegex(CaptureError, 'whole recorder seconds'):
                insert([], {'start': start, 'samples': samples}, 2)

    def test_markers_are_named_distinct_observations(self):
        first = {'name': 'a', 'tick': 5, 'earliest': 7, 'latest': 8}
        with self.assertRaisesRegex(CaptureError, 'unique'):
            markers([first, dict(first, tick=6)])
        with self.assertRaisesRegex(CaptureError, 'reversed'):
            markers([dict(first, latest=6)])

    def test_tape_settings_require_valid_ids_and_half_open_intervals(self):
        data = {'tape': 'press', 'rate': 2, 'restricted': [[3, 5]], 'markers': []}
        self.assertEqual(register(data)['restricted'], ((3, 5),))
        for replacement in (dict(tape='../other'), dict(restricted=[[2, 2]]), dict(rate=0)):
            with self.subTest(replacement=replacement), self.assertRaises(CaptureError):
                register(dict(data, **replacement))
