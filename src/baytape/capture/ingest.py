import re
from collections.abc import Mapping

from .contracts import CaptureError, Marker, Recorder, Strip


NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z')
MAX_TICK = 10**12
MAX_RATE = 48_000
MAX_STRIP = 1_440_000


def object_fields(value, names):
    if not isinstance(value, Mapping) or not names.issubset(value):
        raise CaptureError(f'expected object containing {", ".join(sorted(names))}')
    return value


def name(value, label='identifier'):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise CaptureError(f'invalid {label}')
    return value


def integer(value, label, minimum=-MAX_TICK, maximum=MAX_TICK):
    if type(value) is not int or not minimum <= value <= maximum:
        raise CaptureError(f'invalid {label}: expected integer between {minimum} and {maximum}')
    return value


def pair(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise CaptureError(f'invalid {label}: expected pair')
    lower = integer(value[0], f'{label} start')
    upper = integer(value[1], f'{label} end')
    if lower >= upper:
        raise CaptureError(f'invalid {label}: end must follow start')
    return lower, upper


def marker(payload):
    fields = object_fields(payload, {'name', 'tick', 'earliest', 'latest'})
    result = Marker(name(fields['name'], 'marker name'), integer(fields['tick'], 'marker tick'),
                    integer(fields['earliest'], 'earliest observation'),
                    integer(fields['latest'], 'latest observation'))
    if result.earliest > result.latest:
        raise CaptureError('station marker bounds are reversed')
    return result


def marker_set(rows):
    if not isinstance(rows, (list, tuple)) or len(rows) > 1024:
        raise CaptureError('expected at most 1024 recorder markers')
    result = tuple(marker(row) for row in rows)
    if len({mark.name for mark in result}) != len(result):
        raise CaptureError('marker names must be unique')
    return result


def decode_strip(payload):
    fields = object_fields(payload, {'start', 'samples'})
    values = fields['samples']
    if not isinstance(values, (list, tuple)) or not 0 < len(values) <= MAX_STRIP:
        raise CaptureError('invalid strip sample count')
    start = integer(fields['start'], 'source frame')
    if start + len(values) > MAX_TICK:
        raise CaptureError('strip ends outside capture timeline')
    samples = tuple(integer(sample, 'PCM sample', -32768, 32767) for sample in values)
    return Strip(start, samples)


def recorder(payload):
    fields = object_fields(payload, {'tape', 'rate', 'markers', 'restricted'})
    restrictions = fields['restricted']
    if not isinstance(restrictions, (list, tuple)) or len(restrictions) > 1024:
        raise CaptureError('expected at most 1024 restricted intervals')
    return Recorder(name(fields['tape'], 'tape'), integer(fields['rate'], 'sample rate', 1, MAX_RATE),
                    marker_set(fields['markers']), tuple(pair(row, 'restricted interval') for row in restrictions))
