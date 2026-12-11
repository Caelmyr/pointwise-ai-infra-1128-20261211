from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile
from threading import Barrier, Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from http.server import ThreadingHTTPServer

from baytape.audio.service import raw
from baytape.handoff.service import Desk
from baytape.transport.httpdesk import handler


class TestDeskSession(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name) / 'capture.sqlite'
        self.desk = Desk(self.path)
        self.addCleanup(self.desk.close)
        self.tape = 'mill-03'
        self.marks = [
            {'name': 'lift', 'tick': 20, 'earliest': 31, 'latest': 31},
            {'name': 'spool', 'tick': 30, 'earliest': 41, 'latest': 41},
        ]
        self.tape_settings = {'tape': self.tape, 'rate': 4, 'markers': self.marks, 'restricted': []}
        self.desk.apply('register', self.tape_settings)

    def append(self, start, samples):
        data = {'tape': self.tape, 'strip': {'start': start, 'samples': samples}}
        return self.desk.apply('append', data)

    def test_concurrent_idempotent_upload_keeps_both_disjoint_sources(self):
        parties = Barrier(3, timeout=5)
        payloads = [(80, [1, 0, -2, 41]), (84, [3, 2, -1, 84]), (80, [1, 0, -2, 41])]

        def commit(spec):
            worker = Desk(self.path)
            try:
                parties.wait()
                return worker.apply('append', {'tape': self.tape, 'strip': {'start': spec[0], 'samples': spec[1]}})
            finally:
                worker.close()

        with ThreadPoolExecutor(max_workers=3) as pool:
            states = list(pool.map(commit, payloads))
        self.assertEqual(sum(state['changed'] for state in states), 2)
        catalog = self.desk.apply('catalog', {'tape': self.tape})
        self.assertEqual(catalog['capture_revision'], 2)
        self.assertEqual(catalog['source'], [[20, 22]])
        self.assertEqual(catalog['station'], [(31, 33)])
        self.assertEqual(catalog['source_profile']['frames'], 8)
        self.assertTrue(catalog['clock_coverage']['mapped'])

    def test_concurrent_reissue_returns_one_stored_receipt(self):
        self.append(80, [4, 2, 0, -1, -3, 50, 77, 9])
        params = {'tape': self.tape, 'ticket': 'second-noise', 'window': [31, 33]}
        self.desk.apply('draft', params)
        parties = Barrier(2, timeout=5)

        def issue():
            worker = Desk(self.path)
            try:
                parties.wait()
                return worker.apply('issue', params)
            finally:
                worker.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(issue)
            second = pool.submit(issue)
            issued = [first.result(), second.result()]
        self.assertEqual(issued[0], issued[1])
        receipts = self.desk.apply('receipts', {'tape': self.tape})['receipts']
        self.assertEqual([row['ticket'] for row in receipts], ['second-noise'])
        self.assertEqual(receipts[0]['sha256'], issued[0]['audio']['sha256'])
        self.assertEqual(receipts[0]['capture_revision'], 1)
        self.assertEqual(receipts[0]['requested'], [31, 33])
        self.assertEqual(receipts[0]['source_seconds'], 2)

    def test_capture_coverage_and_schedule_before_manual_diagnosis(self):
        self.append(80, [5, -1, 0, 30])
        self.append(96, [-5, 1, 0, -30, 149, -128, 1, 0])
        state = self.desk.apply('catalog', {'tape': self.tape})
        source = state['source_profile']
        self.assertEqual(source['range'], [20, 26])
        self.assertEqual(source['seconds'], 3)
        self.assertEqual(source['internal_gaps'], [[21, 24]])
        self.assertEqual(state['clock_coverage']['station_internal_gaps'], [(32, 35)])
        self.assertEqual(state['sample_rate'], 4)
        self.assertEqual(state['marker_names'], ['lift', 'spool'])
        self.assertEqual(state['restricted_count'], 0)
        schedule = self.desk.apply('schedule', {'tape': self.tape, 'window': [30, 36]})
        self.assertTrue(schedule['station_alignment'])
        self.assertEqual(schedule['coverage']['covered_open_seconds'], 2)
        self.assertEqual(schedule['coverage']['restricted_seconds'], 0)

    def test_reading_other_tape_does_not_reuse_station_coordinates(self):
        first = self.desk.apply('diagnose', {'tape': self.tape})
        other = 'mill-04'
        alternate = dict(self.tape_settings, tape=other, markers=[])
        self.desk.apply('register', alternate)
        self.desk.apply('append', {'tape': other, 'strip': {'start': 80, 'samples': [1, 2, 3, 4]}})
        actual = self.desk.apply('catalog', {'tape': other})
        self.assertEqual(first['offset'], 11)
        self.assertEqual(first['extent']['recorder'], [20, 30])
        self.assertEqual(first['extent']['station'], [31, 41])
        self.assertTrue(all(row['in_observation'] for row in first['translated']))
        self.assertEqual([row['station_tick'] for row in first['translated']], [31, 41])
        self.assertEqual([item['outside_by'] for item in first['margins']], [0, 0])
        self.assertFalse(actual['clock_coverage']['mapped'])
        self.assertEqual(actual['source'], [[20, 21]])
        self.assertEqual(actual['station'], [])

    def test_live_http_returns_same_issued_wav_and_validates_request_media(self):
        self.append(80, [0, -12, 0, 15, 117, 0, 22, -4])
        with ThreadingHTTPServer(('127.0.0.1', 0), handler(self.path)) as server:
            server_thread = Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
            server_thread.start()
            host, port = server.server_address
            base = f'http://{host}:{port}'

            def post(path, data, media='application/json'):
                body = json.dumps(data).encode('utf-8') if not isinstance(data, bytes) else data
                req = Request(base + '/api/' + path, data=body, headers={'Content-Type': media})
                return urlopen(req, timeout=2)

            try:
                with urlopen(base + '/healthz', timeout=2) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(json.load(response)['state'], 'ready')
                params = {'tape': self.tape, 'ticket': 'after-valve', 'window': [31, 33]}
                with post('draft', params) as response:
                    draft = json.load(response)
                    self.assertEqual(response.headers['Cache-Control'], 'no-store')
                with post('issue', params) as response:
                    issued = json.load(response)
                with post('play', dict(params, target='listen')) as response:
                    heard = json.load(response)
                self.assertEqual(heard, issued)
                self.assertEqual(heard['audio']['sha256'], draft['audio']['sha256'])
                self.assertEqual(heard['audio']['rate'], 4)
                self.assertEqual(heard['audio']['frame_count'], 8)
                self.assertEqual(heard['available'], [[31, 33]])
                self.assertEqual(heard['capture_revision'], 1)
                content = raw(heard['wav'])
                self.assertEqual(hashlib.sha256(content).hexdigest(), heard['audio']['sha256'])
                for request, code in [(lambda: post('get', params, 'text/plain'), 415),
                                      (lambda: post('get', b'{?'), 400)]:
                    with self.subTest(code=code), self.assertRaises(HTTPError) as raised:
                        request()
                    self.assertEqual(raised.exception.code, code)
                    raised.exception.close()
            finally:
                server.shutdown()
                server_thread.join(timeout=2)

    def test_rejected_upload_never_advances_existing_ticket_or_catalog(self):
        self.append(80, [3, 4, 7, 9, -1, -2, 0, 8])
        data = {'tape': self.tape, 'ticket': 'review', 'window': [31, 33]}
        preview = self.desk.apply('draft', data)
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            self.append(84, [2, 4, 6, 8, 10, 12, 14, 16])
        catalog = self.desk.apply('catalog', data)
        self.assertEqual(catalog['capture_revision'], 1)
        self.assertEqual(catalog['station'], [(31, 33)])
        self.assertEqual(self.desk.apply('preview', data), preview)
        stored = self.desk.apply('issue', data)
        self.assertEqual(stored['capture_revision'], 1)
        self.assertEqual(stored['audio']['sha256'], preview['audio']['sha256'])
        self.assertEqual(stored['audio']['frame_count'], 8)
        self.assertEqual(stored['positions'], [31, 32])
        self.assertEqual(stored['audio']['peak'], 9)
        self.assertEqual(stored['holes'], [])
        self.assertEqual(stored['written_ranges'], [[31, 33]])

    def test_waveform_reads_only_the_requested_frame_tail(self):
        self.append(80, [7, 0, -1, 8, -61, 2, 0, 6, 118, -127, 44, 4])
        data = {'tape': self.tape, 'ticket': 'tail', 'window': [31, 34]}
        self.desk.apply('draft', data)
        issue = self.desk.apply('issue', data)
        result = self.desk.apply('waveform', dict(data, frame_start=7, frame_stop=12, bucket_frames=3))
        self.assertEqual(result['ticket'], issue['ticket'])
        self.assertEqual(result['buckets'], [
            {'bucket_frames': 3, 'frames': [7, 10], 'peak': 127, 'min': -127, 'max': 118, 'nonzero': 3},
            {'bucket_frames': 3, 'frames': [10, 12], 'peak': 44, 'min': 4, 'max': 44, 'nonzero': 2},
        ])
