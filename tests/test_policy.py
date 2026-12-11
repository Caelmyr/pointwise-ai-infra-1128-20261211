import unittest

from baytape.policy.contracts import PlaybackError
from baytape.policy.service import by_availability, contains, describe, play_check, union


class TestPolicy(unittest.TestCase):
    def test_schedule_merges_clips_and_preserves_gaps(self):
        actual = describe([(9, 11), (3, 4), (2, 5), (5, 7)], (3, 10))
        self.assertEqual(actual, {'restricted': [(3, 7), (9, 10)], 'open': [(7, 9)]})

    def test_membership_respects_half_open_end(self):
        held = union([(20, 21), (22, 25), (26, 27)])
        self.assertEqual([contains(held, second) for second in (19, 20, 21, 22, 24, 25, 26, 27)],
                         [False, True, False, True, True, False, True, False])

    def test_overlay_uses_full_coordinate_span_even_with_hole(self):
        descriptor = {'requested': [2, 5], 'positions': [2, 3, 4], 'holes': [3]}
        self.assertEqual(play_check(descriptor, 'overlay').describe(), {'target': 'overlay', 'start': 2, 'seconds': 3})
        with self.assertRaisesRegex(PlaybackError, 'real audio'):
            play_check(descriptor, 'listen')

    def test_listener_takes_continuous_shorter_excerpt(self):
        descriptor = {'requested': [2, 6], 'positions': [4, 5], 'holes': []}
        self.assertEqual(play_check(descriptor, 'listen').describe()['seconds'], 2)
        with self.assertRaisesRegex(PlaybackError, 'complete station timeline'):
            play_check(descriptor, 'overlay')

    def test_disjoint_or_empty_fragments_cannot_be_listened_to(self):
        for values in ([], [1, 3]):
            with self.subTest(values=values), self.assertRaises(PlaybackError):
                play_check({'requested': [1, 4], 'positions': values, 'holes': []}, 'listen')

    def test_playback_target_has_known_contract(self):
        with self.assertRaisesRegex(PlaybackError, 'unknown playback'):
            play_check({}, 'archive')

    def test_availability_has_separate_source_and_hole_spans(self):
        self.assertEqual(by_availability([3, 4, 5, 6, 7], [4, 5]),
                         {'available': [(3, 4), (6, 8)], 'holes': [(4, 6)]})
        with self.assertRaisesRegex(ValueError, 'unknown hole'):
            by_availability([3], [2])
