from dataclasses import dataclass


ACTIONS = ('register', 'append', 'diagnose', 'catalog', 'schedule', 'levels', 'draft', 'preview', 'issue', 'get', 'play', 'waveform', 'receipts')
MAX_BODY = 12_000_000


@dataclass(frozen=True)
class Reply:
    status: int
    body: dict
