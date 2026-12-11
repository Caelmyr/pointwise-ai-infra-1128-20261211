"""Regression tests for the GSB timing / restricted-handoff / late-supplement chain.

These cases encode the three duty-desk incidents described in the task:
  1. marker intervals must intersect to one integer clock offset (the 18/21 pair
     has unique offset 2, not the averaged 3);
  2. station-restricted seconds must never be audible in an outbound WAV, while
     real zero amplitude stays distinguishable from a missing source;
  3. a first issue after a late strip supplement compiles the latest legal
     content, the original preview stays frozen, and older receipts survive
     cross-process reads.
"""

import base64
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from baytape.audio.service import verify_export
from baytape.capture.contracts import Marker
from baytape.handoff.contracts import Missing
from baytape.handoff.service import Desk
from baytape.policy.contracts import PlaybackError
from baytape.timing.contracts import ClockEvidenceError
from baytape.timing.estimate import require_unique, resolve
from baytape.timing.service import clock_summary, diagnose


def pcm_samples(asset_or_bytes):
    data = base64.b64decode(asset_or_bytes['wav']) if isinstance(asset_or_bytes, dict) else asset_or_bytes
    with wave.open(io.BytesIO(data), 'rb') as stream:
        count = stream.getnframes()
        return list(struct.unpack(f'<{count}h', stream.readframes(count)))


def marker_rows(rows):
    return [Marker(name=r['name'], tick=r['tick'], earliest=r['earliest'], latest=r['latest']) for r in rows]


def diag(rows):
    return diagnose(marker_rows(rows))


class TestClockIntersection(unittest.TestCase):
    INCIDENT = [
        {'name': 'machine-18', 'tick': 18, 'earliest': 18, 'latest': 20},
        {'name': 'machine-21', 'tick': 21, 'earliest': 23, 'latest': 29},
    ]

    def test_reported_incident_pair_resolves_to_shared_offset_two(self):
        report = diag(self.INCIDENT)
        self.assertEqual(report['offset'], 2)
        self.assertEqual(report['status'], 'unique')
        self.assertEqual(report['resolution']['feasible_offset'], [2, 2])
        self.assertEqual(report['outside'], [])
        summary = clock_summary(marker_rows(self.INCIDENT))
        self.assertEqual(summary['offset'], 2)
        self.assertEqual(summary['outside'], [])

    def test_diagnosis_distinguishes_unobserved_conflict_and_ambiguous(self):
        empty = diagnose([])
        self.assertEqual(empty['status'], 'unobserved')
        self.assertIsNone(empty['offset'])
        self.assertIsNone(empty['resolution']['feasible_offset'])

        conflict = diag([
            {'name': 'front', 'tick': 0, 'earliest': 0, 'latest': 0},
            {'name': 'back', 'tick': 5, 'earliest': 9, 'latest': 9},
        ])
        self.assertEqual(conflict['status'], 'conflict')
        self.assertIsNone(conflict['offset'])
        self.assertEqual(conflict['outside'], ['front', 'back'])
        self.assertEqual(conflict['resolution']['candidate_count'], 0)

        ambiguous = diag([
            {'name': 'a', 'tick': 18, 'earliest': 18, 'latest': 21},  # offsets [0, 3]
            {'name': 'b', 'tick': 21, 'earliest': 23, 'latest': 25},  # offsets [2, 4]
        ])
        self.assertEqual(ambiguous['status'], 'ambiguous')
        self.assertIsNone(ambiguous['offset'])
        self.assertEqual(ambiguous['resolution']['feasible_offset'], [2, 3])
        self.assertEqual(ambiguous['resolution']['candidate_count'], 2)
        self.assertEqual(ambiguous['outside'], [])

    def test_inclusive_endpoints_make_boundary_solution_unique(self):
        # [0,2] and [2,8] meet exactly at the inclusive endpoint offset 2.
        solution = resolve(marker_rows(self.INCIDENT))
        self.assertEqual(solution.status, 'unique')
        self.assertEqual(solution.offset, 2)
        self.assertEqual(require_unique(marker_rows(self.INCIDENT)).offset, 2)

    def test_unresolved_clock_blocks_excerpt_chain(self):
        for rows in ([], [
            {'name': 'a', 'tick': 0, 'earliest': 0, 'latest': 10},
            {'name': 'b', 'tick': 5, 'earliest': 20, 'latest': 21},
        ]):
            with self.subTest(rows=rows), self.assertRaises(ClockEvidenceError):
                require_unique(marker_rows(rows))
            with tempfile.TemporaryDirectory() as folder:
                desk = Desk(Path(folder) / 'desk.sqlite')
                try:
                    desk.apply('register', {'tape': 'bad', 'rate': 1, 'restricted': [], 'markers': rows})
                    with self.assertRaises(ClockEvidenceError):
                        desk.apply('draft', {'tape': 'bad', 'ticket': 't', 'window': [0, 2]})
                    with self.assertRaises(Missing):
                        desk.apply('get', {'tape': 'bad', 'ticket': 't'})
                finally:
                    desk.close()


class TestRestrictedOutboundRule(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = Path(self.folder.name) / 'desk.sqlite'
        self.desk = Desk(self.db)
        self.addCleanup(self.desk.close)
        # offset +10: station 20..24 <-> recorder 10..14; middle station second 22 restricted.
        self.desk.apply('register', {'tape': 'rest-mid', 'rate': 2, 'restricted': [[22, 23]], 'markers': [
            {'name': 'a', 'tick': 10, 'earliest': 20, 'latest': 20},
            {'name': 'b', 'tick': 14, 'earliest': 24, 'latest': 24},
        ]})
        self.desk.apply('append', {'tape': 'rest-mid', 'strip': {
            'start': 20, 'samples': [100, 101, 110, 111, 120, 121, 130, 131, 140, 141]}})

    def test_restricted_second_is_masked_and_ranges_are_explicit(self):
        draft = self.desk.apply('draft', {'tape': 'rest-mid', 'ticket': 'full', 'window': [20, 25]})
        issued = self.desk.apply('issue', {'tape': 'rest-mid', 'ticket': 'full'})
        expected = [100, 101, 110, 111, 0, 0, 130, 131, 140, 141]
        self.assertEqual(pcm_samples(issued), expected)
        self.assertEqual(issued['audio']['frame_count'], 10)
        self.assertEqual(issued['positions'], [20, 21, 22, 23, 24])
        self.assertEqual(issued['holes'], [])
        self.assertEqual(issued['restricted_seconds'], [22])
        self.assertEqual(issued['restricted_spans'], [[22, 23]])
        self.assertEqual(issued['deliverable_ranges'], [[20, 22], [23, 25]])
        states = {row['second']: row['status'] for row in issued['timeline']}
        self.assertEqual(states, {20: 'audio', 21: 'audio', 22: 'restricted', 23: 'audio', 24: 'audio'})
        self.assertEqual(issued['station_frame_ranges'], [{'station': [20, 25], 'frames': [0, 10]}])
        for row in issued['timeline']:
            index = row['second'] - 20
            self.assertEqual(row['wav_frames'], [index * 2, (index + 1) * 2])
            self.assertEqual(row['source_frames'], [(row['second'] - 10) * 2, (row['second'] - 9) * 2])
        self.assertEqual(pcm_samples(draft), expected)

    def test_overlay_gets_full_axis_listen_refuses_the_middle_gap(self):
        self.desk.apply('draft', {'tape': 'rest-mid', 'ticket': 'full', 'window': [20, 25]})
        issued = self.desk.apply('issue', {'tape': 'rest-mid', 'ticket': 'full'})
        overlay = self.desk.apply('play', {'tape': 'rest-mid', 'ticket': 'full', 'target': 'overlay'})
        self.assertEqual(overlay, issued)
        self.assertTrue(overlay['delivery']['overlay']['accepted'])
        self.assertFalse(overlay['delivery']['listen']['accepted'])
        with self.assertRaisesRegex(PlaybackError, 'real audio') as raised:
            self.desk.apply('play', {'tape': 'rest-mid', 'ticket': 'full', 'target': 'listen'})
        self.assertIn('[20,22)', str(raised.exception))
        self.assertIn('[23,25)', str(raised.exception))

    def test_two_independent_side_windows_work_for_both_consumers_and_export(self):
        sides = [([20, 22], [100, 101, 110, 111]), ([23, 25], [130, 131, 140, 141])]
        for window, samples in sides:
            ticket = f'side-{window[0]}-{window[1]}'
            self.desk.apply('draft', {'tape': 'rest-mid', 'ticket': ticket, 'window': window})
            asset = self.desk.apply('issue', {'tape': 'rest-mid', 'ticket': ticket})
            self.assertEqual(pcm_samples(asset), samples)
            for target in ('overlay', 'listen'):
                item = self.desk.apply('play', {'tape': 'rest-mid', 'ticket': ticket, 'target': target})
                self.assertEqual(pcm_samples(item), samples)
                self.assertTrue(item['delivery']['listen']['accepted'])
            destination = Path(self.folder.name) / f'{ticket}.wav'
            size = verify_export(asset['wav'], asset['audio'], destination)
            self.assertEqual(size, destination.stat().st_size)
            with wave.open(str(destination), 'rb') as stream:
                self.assertEqual((stream.getframerate(), stream.getnframes()), (2, 4))
                frames = stream.readframes(4)
            self.assertEqual(list(struct.unpack('<4h', frames)), samples)

    def test_real_zero_capture_is_distinct_from_missing_source(self):
        self.desk.apply('register', {'tape': 'silence', 'rate': 1, 'restricted': [], 'markers': [
            {'name': 'a', 'tick': 0, 'earliest': 0, 'latest': 0},
            {'name': 'b', 'tick': 3, 'earliest': 3, 'latest': 3}]})
        self.desk.apply('append', {'tape': 'silence', 'strip': {'start': 0, 'samples': [0]}})
        asset = self.desk.apply('draft', {'tape': 'silence', 'ticket': 'z', 'window': [0, 2]})
        by_second = {row['second']: row for row in asset['timeline']}
        self.assertEqual(by_second[0]['status'], 'silence')
        self.assertTrue(by_second[0]['zero_amplitude'])
        self.assertTrue(by_second[0]['captured'])
        self.assertEqual(by_second[1]['status'], 'missing')
        self.assertFalse(by_second[1]['captured'])
        self.assertEqual(asset['holes'], [1])
        self.assertEqual(pcm_samples(asset), [0, 0])


class TestLateSupplementFirstIssue(unittest.TestCase):
    def test_preview_frozen_issue_takes_latest_and_receipts_survive_reopen(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = Path(folder.name) / 'desk.sqlite'
        desk = Desk(db)
        desk.apply('register', {'tape': 'night22', 'rate': 2, 'restricted': [[24, 25]], 'markers': [
            {'name': 'm18', 'tick': 18, 'earliest': 18, 'latest': 20},
            {'name': 'm21', 'tick': 21, 'earliest': 23, 'latest': 29}]})
        desk.apply('append', {'tape': 'night22', 'strip': {'start': 32, 'samples': [180, 181, 190, 191]}})
        old = desk.apply('issue', desk.apply('draft', {
            'tape': 'night22', 'ticket': 'old18', 'window': [18, 20]}))
        desk.apply('append', {'tape': 'night22', 'strip': {'start': 36, 'samples': [200, 201, 210, 211]}})
        desk.apply('append', {'tape': 'night22', 'strip': {'start': 42, 'samples': [230, 231, 240, 241]}})
        preview = desk.apply('draft', {'tape': 'night22', 'ticket': 'late', 'window': [20, 25]})
        preview_pcm = [200, 201, 210, 211, 0, 0, 230, 231, 0, 0]
        self.assertEqual(pcm_samples(preview), preview_pcm)
        preview_sha = preview['audio']['sha256']
        supplement = desk.apply('append', {'tape': 'night22', 'strip': {'start': 40, 'samples': [220, 221]}})
        self.assertTrue(supplement['changed'])
        self.assertEqual(supplement['capture_revision'], 4)
        issued = desk.apply('issue', {'tape': 'night22', 'ticket': 'late'})
        issued_pcm = [200, 201, 210, 211, 220, 221, 230, 231, 0, 0]
        self.assertEqual(pcm_samples(issued), issued_pcm)
        self.assertEqual(preview['capture_revision'], 3)
        self.assertEqual(issued['capture_revision'], 4)
        stored_preview = desk.apply('preview', {'tape': 'night22', 'ticket': 'late'})
        self.assertEqual(stored_preview['audio']['sha256'], preview_sha)
        self.assertEqual(pcm_samples(stored_preview), preview_pcm)
        repeat = desk.apply('issue', {'tape': 'night22', 'ticket': 'late'})
        self.assertEqual(repeat['audio']['sha256'], issued['audio']['sha256'])
        desk.close()

        reopened = Desk(db)
        try:
            old_read = reopened.apply('get', {'tape': 'night22', 'ticket': 'old18'})
            late_read = reopened.apply('get', {'tape': 'night22', 'ticket': 'late'})
            receipts = reopened.apply('receipts', {'tape': 'night22'})['receipts']
        finally:
            reopened.close()
        self.assertEqual(old_read['audio']['sha256'], old['audio']['sha256'])
        self.assertEqual(pcm_samples(old_read), [180, 181, 190, 191])
        self.assertEqual(late_read['audio']['sha256'], issued['audio']['sha256'])
        self.assertEqual(pcm_samples(late_read), issued_pcm)
        indexed = {row['ticket']: row for row in receipts}
        self.assertEqual(indexed['old18']['capture_revision'], 1)
        self.assertEqual(indexed['late']['capture_revision'], 4)
        self.assertEqual(indexed['late']['requested'], [20, 25])


class TestCliRealEntries(unittest.TestCase):
    def test_cli_draft_supplement_issue_preview_and_export(self):
        root = Path(__file__).resolve().parents[1]
        env = dict(os.environ, PYTHONPATH=str(root / 'src'),
                   PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
        with tempfile.TemporaryDirectory() as folder_name:
            folder = Path(folder_name)
            db = folder / 'cli.sqlite'

            def cli(action, payload=None, wav_out=None, check=True):
                args = [sys.executable, '-m', 'baytape', '--db', str(db), action]
                if payload is not None:
                    args.append(json.dumps(payload))
                if wav_out is not None:
                    args += ['--wav-out', str(wav_out)]
                proc = subprocess.run(args, env=env, capture_output=True, text=True, encoding='utf-8')
                if check:
                    self.assertEqual(proc.returncode, 0, f'{action}: {proc.stderr}')
                return proc

            (folder / 'register.json').write_text(json.dumps({
                'tape': 'cli22', 'rate': 2, 'restricted': [[24, 25]], 'markers': [
                    {'name': 'm18', 'tick': 18, 'earliest': 18, 'latest': 20},
                    {'name': 'm21', 'tick': 21, 'earliest': 23, 'latest': 29}]}), encoding='utf-8')
            reg = subprocess.run(
                [sys.executable, '-m', 'baytape', '--db', str(db), 'register',
                 '@' + str(folder / 'register.json')], env=env, capture_output=True, text=True)
            self.assertEqual(reg.returncode, 0, reg.stderr)
            for name, start, samples in [
                ('c0', 32, [180, 181, 190, 191]),
                ('c20', 36, [200, 201, 210, 211]),
                ('c23', 42, [230, 231, 240, 241]),
            ]:
                path = folder / f'{name}.json'
                path.write_text(json.dumps(
                    {'tape': 'cli22', 'strip': {'start': start, 'samples': samples}}), encoding='utf-8')
                up = subprocess.run(
                    [sys.executable, '-m', 'baytape', '--db', str(db), 'append', '@' + str(path)],
                    env=env, capture_output=True, text=True)
                self.assertEqual(up.returncode, 0, up.stderr)

            cli('draft', {'tape': 'cli22', 'ticket': 'old18', 'window': [18, 20]})
            cli('issue', {'tape': 'cli22', 'ticket': 'old18'})
            preview = json.loads(cli('draft', {
                'tape': 'cli22', 'ticket': 'late', 'window': [20, 25]}).stdout)
            self.assertEqual(pcm_samples(preview), [200, 201, 210, 211, 0, 0, 230, 231, 0, 0])

            preview_export = folder / 'preview-original.wav'
            cli('preview', {'tape': 'cli22', 'ticket': 'late'}, preview_export)
            self.assertEqual(pcm_samples(preview_export.read_bytes()),
                             [200, 201, 210, 211, 0, 0, 230, 231, 0, 0])

            (folder / 'c22.json').write_text(json.dumps(
                {'tape': 'cli22', 'strip': {'start': 40, 'samples': [220, 221]}}), encoding='utf-8')
            up = subprocess.run(
                [sys.executable, '-m', 'baytape', '--db', str(db), 'append', '@' + str(folder / 'c22.json')],
                env=env, capture_output=True, text=True)
            self.assertEqual(up.returncode, 0, up.stderr)

            issued = json.loads(cli('issue', {'tape': 'cli22', 'ticket': 'late'}).stdout)
            self.assertEqual(pcm_samples(issued), [200, 201, 210, 211, 220, 221, 230, 231, 0, 0])
            self.assertEqual(issued['capture_revision'], 4)

            issued_wav = folder / 'issued-late.wav'
            cli('get', {'tape': 'cli22', 'ticket': 'late'}, issued_wav)
            self.assertEqual(pcm_samples(issued_wav.read_bytes()),
                             [200, 201, 210, 211, 220, 221, 230, 231, 0, 0])

            old_wav = folder / 'old18.wav'
            cli('get', {'tape': 'cli22', 'ticket': 'old18'}, old_wav)
            self.assertEqual(pcm_samples(old_wav.read_bytes()), [180, 181, 190, 191])

            listen_wav = folder / 'old18-listen.wav'
            cli('play', {'tape': 'cli22', 'ticket': 'old18', 'target': 'listen'}, listen_wav)
            self.assertEqual(pcm_samples(listen_wav.read_bytes()), [180, 181, 190, 191])

            # The full [20,25) ticket carries a restricted second; listen must refuse via CLI.
            refused = cli('play', {'tape': 'cli22', 'ticket': 'late', 'target': 'listen'}, check=False)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn('real audio', refused.stderr)

            receipts = json.loads(cli('receipts', {'tape': 'cli22'}).stdout)
            self.assertEqual({row['ticket'] for row in receipts['receipts']}, {'old18', 'late'})
            diagnosis = json.loads(cli('diagnose', {'tape': 'cli22'}).stdout)
            self.assertEqual((diagnosis['offset'], diagnosis['status']), (2, 'unique'))


if __name__ == '__main__':
    unittest.main()
