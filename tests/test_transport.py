import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from baytape.transport.service import bench, demo, dispatch, replay


class TestTransport(unittest.TestCase):
    def test_health_and_route_discovery(self):
        self.assertEqual(dispatch('', 'GET', '/healthz').status, 200)
        routes = dispatch('', 'GET', '/routes').body
        self.assertIn('/api/issue', routes['post'])
        self.assertIn('/api/get', routes['post'])

    def test_unknown_route_and_wrong_method(self):
        self.assertEqual(dispatch('', 'GET', '/unknown').status, 404)
        self.assertEqual(dispatch('', 'GET', '/api/issue').status, 405)

    def test_http_conflict_and_input_errors_have_distinct_status(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'api.sqlite'
            data = {'tape': 'pump', 'markers': [], 'rate': 2, 'restricted': []}
            self.assertEqual(dispatch(path, 'POST', '/api/register', data).status, 200)
            self.assertEqual(dispatch(path, 'POST', '/api/register', data).status, 409)
            self.assertEqual(dispatch(path, 'POST', '/api/draft', []).status, 422)
            self.assertEqual(dispatch(path, 'POST', '/api/catalog', {'tape': 'missing'}).status, 404)

    def test_normal_demo_returns_actual_pcm_measurement(self):
        result = demo()
        self.assertEqual(result['diagnosis']['offset'], 2)
        self.assertEqual(result['audio']['frame_count'], 6)
        self.assertEqual(result['station_seconds'], [10, 11, 12])

    def test_replay_seed_reproduces_same_offsets(self):
        observed = replay(9, 4)
        self.assertEqual(replay(9, 4), observed)
        self.assertEqual(observed['cases'], 4)
        self.assertEqual(replay(23, 32)["cases"], 32)
        with self.assertRaisesRegex(ValueError, 'expected size'):
            replay(1, 0)

    def test_bench_records_actual_one_clip(self):
        report = bench(1)
        self.assertEqual(report['clips'], 1)
        self.assertGreater(report['clips_per_second'], 0)
        self.assertGreater(report['peak_bytes'], 0)

    def test_cli_registers_json_file_and_reopens_for_catalog(self):
        root = Path(__file__).resolve().parents[1]
        env = dict(os.environ, PYTHONPATH=str(root / 'src'), PYTHONDONTWRITEBYTECODE='1')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'cli.sqlite'
            options = Path(folder) / 'capture.json'
            options.write_text(json.dumps({'tape': 'test', 'markers': [], 'rate': 1, 'restricted': []}))
            command = [sys.executable, '-m', 'baytape', '--db', str(path)]
            subprocess.run(command + ['register', '@' + str(options)], env=env, capture_output=True, check=True)
            status = subprocess.run(command + ['catalog', '{"tape":"test"}'], env=env,
                                    capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(status.stdout)['capture_revision'], 0)
