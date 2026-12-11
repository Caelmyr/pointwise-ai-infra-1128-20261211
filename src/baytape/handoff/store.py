import json
import sqlite3
from contextlib import contextmanager

from .contracts import Missing


class Ledger:
    def __init__(self, path):
        self.connection = sqlite3.connect(path, timeout=4, isolation_level=None)
        self.connection.execute('PRAGMA journal_mode=WAL')
        self.connection.execute('''CREATE TABLE IF NOT EXISTS objects (
            id TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )''')

    def close(self):
        self.connection.close()

    @contextmanager
    def transaction(self):
        self.connection.execute('BEGIN IMMEDIATE')
        try:
            yield
        except BaseException:
            self.connection.rollback()
            raise
        else:
            self.connection.commit()

    def find(self, key):
        row = self.connection.execute('SELECT value FROM objects WHERE id=?', (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def get(self, key):
        found = self.find(key)
        if found is None:
            raise Missing(f'{key.partition("/")[0]} record does not exist')
        return found

    def save(self, key, value):
        payload = json.dumps(value, separators=(',', ':'), allow_nan=False)
        self.connection.execute('''INSERT INTO objects VALUES (?, ?)
            ON CONFLICT(id) DO UPDATE SET value=excluded.value''', (key, payload))

    def keys(self, kind, tape):
        prefix = f'{kind}/{tape}/'
        rows = self.connection.execute('SELECT id FROM objects WHERE id>=? AND id<? ORDER BY id',
                                       (prefix, prefix[:-1] + '0'))
        return [key[len(prefix):] for (key,) in rows]

    def check_receipts(self, tape):
        """List signed receipt headers under a single read snapshot."""
        prefix = f'issued/{tape}/'
        query = """SELECT id,
                    json_extract(value, '$.requested'),
                    json_extract(value, '$.capture_revision'),
                    json_extract(value, '$.audio.sha256'),
                    json_extract(value, '$.source_seconds')
                   FROM objects WHERE id >= ? AND id < ? ORDER BY id"""
        upper = prefix[:-1] + '0'
        return [
            {
                'ticket': key[len(prefix):],
                'requested': json.loads(requested),
                'capture_revision': revision,
                'sha256': checksum,
                'source_seconds': seconds,
            }
            for key, requested, revision, checksum, seconds in self.connection.execute(query, (prefix, upper))
        ]
