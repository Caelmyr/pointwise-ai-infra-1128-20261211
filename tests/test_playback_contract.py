import base64
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
import wave

from baytape.audio.contracts import AudioError
from baytape.audio.service import encode, inspect, verify, verify_export, waveform
from baytape.handoff.service import Desk
from baytape.policy.contracts import PlaybackError
from baytape.policy.service import playback_profiles, schedule_coverage, stored_timeline


def signal(asset):
    data = base64.b64decode(asset['wav'])
    with wave.open(io.BytesIO(data), 'rb') as audio:
        return list(value[0] for value in struct.iter_unpack('<h', audio.readframes(audio.getnframes())))


class TestPlaybackContract(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.desk = Desk(self.path / 'work.sqlite')
        self.addCleanup(self.desk.close)
        self.tape = 'press-z'
        self.request = {'ticket': 'lead', 'window': [14, 19]}
        self.send('register', rate=3, restricted=[[17, 18]], markers=[
            {'name': 'bell', 'tick': 20, 'earliest': 14, 'latest': 14},
            {'name': 'alarm', 'tick': 32, 'earliest': 26, 'latest': 26},
        ])

    def send(self, action, **values):
        return self.desk.apply(action, dict(values, tape=self.tape))

    def test_covered_window_reaches_both_consumers_on_open_seconds(self):
        self.send('append', strip={'start': 63, 'samples': [0, -7, 8, 24, 17, 18]})
        parameters = {'ticket': 'short', 'window': [15, 17]}
        self.send('draft', **parameters)
        asset = self.send('issue', **parameters)
        contracts = playback_profiles()
        for consumer, rules in contracts.items():
            with self.subTest(consumer=consumer):
                expected = consumer == 'overlay'
                self.assertEqual(rules['requires_full_window'], expected)
                item = self.send('play', ticket=parameters['ticket'], target=consumer)
                self.assertEqual(asset, item)
                self.assertEqual(item['available'], [[15, 17]])
                self.assertEqual(item['station_frame_ranges'], [{'station': [15, 17], 'frames': [0, 6]}])
                self.assertEqual(signal(item), [0, -7, 8, 24, 17, 18])

    def test_gap_views_have_half_open_station_and_recorder_endpoints(self):
        self.send('append', strip={'start': 66, 'samples': [1, 4, 2]})
        self.send('append', strip={'start': 60, 'samples': [7, -2, -9]})
        views = self.send('levels', window=self.request['window'])
        self.assertEqual(views['frame_bounds'], [60, 75])
        self.assertEqual(views['gaps'], [[15, 16], [17, 19]])
        self.assertEqual(views['edges'], {'source_extent': [14, 17], 'missing_head': 0, 'missing_tail': 2})
        self.assertEqual(views['source_profile']['absent'], [[21, 22], [23, 25]])
        for index, row in enumerate(views['guide']):
            with self.subTest(index=index):
                self.assertEqual(row['station_second'], 14 + index)
                self.assertEqual(row['source_frames'], [60 + index * 3, 63 + index * 3])
                self.assertEqual(row['excerpt_index'], index)
                self.assertEqual(row['capture_present'], index in (0, 2))

    def test_receipts_and_waveform_use_signed_bytes_after_reopen(self):
        self.send('append', strip={'start': 60, 'samples': [4, 0, -3, -7, 8, 0, 0, 2, 4]})
        parameters = {'ticket': 'bounded', 'window': [14, 17]}
        self.send('draft', **parameters)
        asset = self.send('issue', **parameters)
        handle = Desk(self.path / 'work.sqlite')
        try:
            receipts = handle.apply('receipts', {'tape': self.tape})['receipts']
            saved = handle.apply('waveform', {'tape': self.tape, 'ticket': 'bounded', 'frame_start': 0,
                                              'frame_stop': 9, 'bucket_frames': 4})['buckets']
        finally:
            handle.close()
        self.assertEqual(receipts[0]['sha256'], asset['audio']['sha256'])
        self.assertEqual(receipts[0]['requested'], [14, 17])
        self.assertEqual([row['frames'] for row in saved], [[0, 4], [4, 8], [8, 9]])
        self.assertEqual([row['peak'] for row in saved], [7, 8, 4])
        self.assertEqual([row['nonzero'] for row in saved], [3, 2, 1])

    def test_restricted_schedule_aggregates_intersection_not_union(self):
        result = schedule_coverage([(2, 5), (8, 14)], [(0, 3), (5, 6), (8, 10), (17, 21)], [1, 18])
        self.assertEqual(result['covered_seconds'], 6)
        self.assertEqual(result['restricted_seconds'], 9)
        self.assertEqual(result['covered_restricted_spans'], [(2, 3), (8, 10)])
        self.assertEqual(result['covered_restricted_seconds'], 3)
        self.assertEqual(result['covered_open_seconds'], 3)

    def test_malformed_timeline_is_refused_before_playback(self):
        for positions, holes, message in [([4, 5], [6], 'hole missing'),
                                           ([1, 5], [], 'outside'),
                                           ([4, 5], [4, 4], 'hole missing'),
                                           ([True, 5], [], 'invalid timeline positions'),
                                           ([4, 5], ['4'], 'invalid timeline holes')]:
            with self.subTest(positions=positions, holes=holes):
                with self.assertRaisesRegex(PlaybackError, message):
                    stored_timeline(positions, holes, [3, 6])

    def test_waveform_rejects_late_end_and_empty_extent_is_safe(self):
        source = encode([[-10, -7, 7, 0, 2, 3]], 3)
        self.assertEqual(waveform(source, 6, 6, 2), [])
        for interval, reason in [((0, 7, 3), 'beyond'), ((3, 1, 2), 'extent'),
                                 ((0, 0, 0), 'size'), ((0, 1000, 1), 'too many')]:
            with self.subTest(interval=interval), self.assertRaisesRegex(AudioError, reason):
                waveform(source, *interval)

    def test_local_export_replacement_only_after_integrity_check(self):
        first = encode([[1, 0, 2]], 3)
        second = encode([[2, 4, 0]], 3)
        target = self.path / 'export.wav'
        first_info = inspect(first).describe()
        second_info = inspect(second).describe()
        self.assertEqual(verify_export(first, first_info, target), first_info['bytes'])
        before = target.read_bytes()
        for field in ('rate', 'frame_count', 'bytes'):
            invalid = dict(second_info, **{field: second_info[field] + 1})
            with self.subTest(field=field), self.assertRaisesRegex(AudioError, 'does not match'):
                verify_export(second, invalid, target)
            self.assertEqual(target.read_bytes(), before)
        actual = verify(second, second_info)
        self.assertEqual(hashlib.sha256(actual).hexdigest(), second_info['sha256'])
        verify_export(second, second_info, target)
        self.assertNotEqual(before, target.read_bytes())
        self.assertEqual(list(self.path.glob('*.wav.part')), [])

    def test_edits_to_returned_json_do_not_alter_stored_receipts(self):
        self.send('append', strip={'start': 60, 'samples': [2, 7, 8]})
        parameters = {'ticket': 'frozen', 'window': [14, 15]}
        self.send('draft', **parameters)
        asset = self.send('issue', **parameters)
        frozen = json.loads(json.dumps(asset))
        asset['available'].clear()
        asset['positions'].clear()
        self.assertEqual(self.send('get', ticket='frozen'), frozen)
