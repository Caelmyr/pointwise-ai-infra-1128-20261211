import tempfile
import unittest
from pathlib import Path

from baytape.capture.contracts import CaptureError
from baytape.handoff.contracts import Conflict, Missing
from baytape.handoff.service import Desk
from baytape.transport.service import load_demo


class TestHandoff(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'desk.sqlite'
        self.desk = Desk(self.path)
        self.addCleanup(self.desk.close)
        load_demo(self.desk, 'press')
        self.input = {'tape': 'press', 'ticket': 'alarm', 'window': [10, 13]}

    def test_receipt_survives_reopened_process_connection(self):
        draft = self.desk.apply('draft', self.input)
        self.desk.apply('issue', self.input)
        another = Desk(self.path)
        try:
            asset = another.apply('get', self.input)
            self.assertEqual(asset['audio']['sha256'], draft['audio']['sha256'])
            self.assertEqual(another.apply('play', dict(self.input, target='listen')), asset)
        finally:
            another.close()

    def test_ticket_read_requires_real_issue(self):
        preview = self.desk.apply('draft', self.input)
        with self.assertRaises(Missing):
            self.desk.apply('get', self.input)
        self.assertEqual(self.desk.apply('preview', self.input), preview)

    def test_new_source_cannot_rewrite_an_issued_receipt(self):
        self.desk.apply('draft', self.input)
        first = self.desk.apply('issue', self.input)
        new = self.desk.apply('append', dict(self.input, strip={'start': 22, 'samples': [31, 58]}))
        self.assertGreater(new['capture_revision'], first['capture_revision'])
        self.assertEqual(self.desk.apply('issue', self.input), first)
        with self.assertRaisesRegex(Conflict, 'already issued'):
            self.desk.apply('draft', dict(self.input, refresh=True))

    def test_overlap_rejection_keeps_capture_revision_and_coverage(self):
        before = self.desk.apply('catalog', self.input)
        with self.assertRaises(CaptureError):
            self.desk.apply('append', dict(self.input, strip={'start': 18, 'samples': [2, 2]}))
        self.assertEqual(self.desk.apply('catalog', self.input), before)

    def test_register_refuses_existing_capture(self):
        with self.assertRaisesRegex(Conflict, 'already registered'):
            load_demo(self.desk, 'press')
        self.assertEqual(self.desk.apply('catalog', self.input)['source'], [[8, 11]])

    def test_catalog_is_tape_scoped_and_ordered(self):
        load_demo(self.desk, 'press-aux')
        for ticket in ['z', 'a', 'mid']:
            self.desk.apply('draft', dict(self.input, ticket=ticket))
        self.desk.apply('issue', dict(self.input, ticket='mid'))
        state = self.desk.apply('catalog', self.input)
        self.assertEqual(state['drafts'], ['a', 'mid', 'z'])
        self.assertEqual(state['issued'], ['mid'])
        self.assertEqual(self.desk.apply('catalog', {'tape': 'press-aux'})['drafts'], [])

    def test_schedule_and_levels_use_station_coordinates(self):
        schedule = self.desk.apply('schedule', self.input)
        self.assertEqual(schedule['open'], [(10, 13)])
        self.assertEqual(schedule['restricted'], [])
        self.assertEqual(schedule['coverage']['covered_open_seconds'], 3)
        levels = self.desk.apply('levels', self.input)
        self.assertEqual(levels['frame_bounds'], [16, 22])
        self.assertEqual(levels['levels'][2], {'second': 12, 'low': -50, 'high': 44})

    def test_reusing_preview_ticket_requires_intent(self):
        self.desk.apply('draft', self.input)
        with self.assertRaisesRegex(Conflict, 'preview already exists'):
            self.desk.apply('draft', self.input)
        new = self.desk.apply('draft', dict(self.input, refresh=True, window=[10, 11]))
        self.assertEqual(new['positions'], [10])
