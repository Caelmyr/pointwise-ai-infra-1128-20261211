from bisect import bisect_left
from dataclasses import asdict

from .contracts import CaptureError
from .ingest import decode_strip, marker_set, name, object_fields, recorder


def markers(payload):
    return marker_set(payload)


def strip(payload):
    return decode_strip(payload)


def register(payload):
    return asdict(recorder(payload))


def insert(existing, incoming, rate):
    """Keep disjoint, second-aligned blocks. Retransmission is idempotent."""
    part = strip(incoming)
    if part.start % rate or len(part.samples) % rate:
        raise CaptureError('strip must cover whole recorder seconds')
    index = bisect_left(existing, part.start, key=lambda row: row['start'])
    if index < len(existing) and existing[index]['start'] == part.start:
        if tuple(existing[index]['samples']) == part.samples:
            return False
    if index and existing[index - 1]['start'] + len(existing[index - 1]['samples']) > part.start:
        raise CaptureError('strip overlaps existing audio to its left')
    if index < len(existing) and part.stop > existing[index]['start']:
        raise CaptureError('strip overlaps existing audio to its right')
    existing.insert(index, asdict(part))
    return True


def coverage(rows, rate):
    spans = []
    for row in rows:
        start = row['start'] // rate
        stop = start + len(row['samples']) // rate
        if spans and spans[-1][1] == start:
            spans[-1][1] = stop
        else:
            spans.append([start, stop])
    return spans


def source_profile(rows, rate):
    """Describe recorder-side coverage without scanning waveform samples."""
    intervals = coverage(rows, rate)
    seconds = 0
    missing = []
    previous = None
    for first, last in intervals:
        seconds += last - first
        if previous is not None:
            missing.append([previous, first])
        previous = last
    return {
        'range': [intervals[0][0], intervals[-1][1]] if intervals else None,
        'coverage': intervals,
        'internal_gaps': missing,
        'seconds': seconds,
        'frames': seconds * rate,
        'fragment_count': len(rows),
    }


def registration_view(value):
    """Return desk settings with count and ranges but without PCM payloads."""
    return {
        'tape': value['tape'],
        'sample_rate': value['rate'],
        'marker_names': [row['name'] for row in value['markers']],
        'restricted_count': len(value['restricted']),
        'capture_revision': value['revision'],
    }


def capture_view(current, selected):
    """Count captured and absent source frames in a recorder-side inspection span."""
    lower, upper = selected
    rate = current['rate']
    rows = coverage(current['strips'], rate)
    present = []
    missing = []
    cursor = lower
    for start, stop in rows:
        if stop <= lower:
            continue
        if start >= upper:
            break
        start = max(start, lower)
        stop = min(stop, upper)
        if cursor < start:
            missing.append([cursor, start])
        present.append([start, stop])
        cursor = stop
    if cursor < upper:
        missing.append([cursor, upper])
    result = {'requested': [lower, upper], 'present': present, 'absent': missing}
    result['seconds_present'] = sum(stop - start for start, stop in present)
    result['frames_present'] = result['seconds_present'] * rate
    return result
