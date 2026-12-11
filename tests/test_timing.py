import itertools
import unittest

from baytape.capture.contracts import Marker
from baytape.timing.estimate import to_nearest
from baytape.timing.service import clock_summary, source_to_station, station_to_source


class TestTiming(unittest.TestCase):
    def test_exact_shared_clock_agrees_with_each_marker(self):
        report = clock_summary((Marker('door', 15, 17, 17), Marker('pump', 18, 20, 20)))
        self.assertEqual(report['offset'], 2)
        self.assertEqual(report['outside'], [])
        self.assertEqual(report['station_spacing'][0]['station_gap'], [3, 3])

    def test_report_has_evidence_for_disagreeing_readings(self):
        report = clock_summary((Marker('front', 0, 0, 0), Marker('back', 5, 9, 9)))
        self.assertEqual(report['outside'], ['front', 'back'])
        self.assertEqual(report['observations'][1]['offset_interval'], [4, 4])

    def test_empty_clock_has_no_point_offset(self):
        self.assertEqual(clock_summary([]), {'offset': None, 'marker_count': 0, 'observations': [],
                                            'outside': [], 'station_spacing': [], 'margins': [], 'translated': [],
                                            'extent': {'recorder': None, 'station': None,
                                                       'station_span': None, 'recorder_span': None}})

    def test_fraction_rounding_handles_both_signs_and_ties(self):
        for numerator, expected in [(-7, -4), (-5, -2), (-3, -2), (-1, 0), (1, 0), (3, 2), (7, 4)]:
            with self.subTest(numerator=numerator):
                self.assertEqual(to_nearest(numerator, 2), expected)
        self.assertEqual(to_nearest(8, 3), 3)
        self.assertEqual(to_nearest(-8, 3), -3)

    def test_clock_offset_is_order_invariant_with_large_ticks(self):
        marks = [Marker('a', 10**12 - 30, 10**12 - 13, 10**12 - 13),
                 Marker('b', -10**12, -10**12 + 17, -10**12 + 17), Marker('c', 0, 17, 17)]
        for ordered in itertools.permutations(marks):
            self.assertEqual(clock_summary(ordered)['offset'], 17)

    def test_coordinate_operations_are_inverses_for_signed_offsets(self):
        for offset in (-17, 0, 151):
            self.assertEqual(source_to_station(station_to_source((-8, 14), offset), offset), (-8, 14))
        with self.assertRaises(ValueError):
            station_to_source((1, 2), None)
        with self.assertRaisesRegex(ValueError, 'order'):
            source_to_station((4, 2), 3)

    def test_marker_gap_includes_uncertainty_from_both_ends(self):
        report = clock_summary((Marker('b', 8, 11, 15), Marker('a', 6, 8, 10)))
        self.assertEqual(report['station_spacing'], [{'from': 'a', 'to': 'b',
                                                     'source_gap': 2, 'station_gap': [1, 7]}])
