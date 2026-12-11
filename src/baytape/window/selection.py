from bisect import bisect_right

from ..timing.service import station_to_source
from .contracts import MAX_FRAMES, MAX_SECONDS, StationWindow, TimelineGuide, WindowError


def request(bounds, rate):
    if not isinstance(bounds, (list, tuple)) or len(bounds) != 2:
        raise WindowError('window requires start and stop')
    start, stop = bounds
    if type(start) is not int or type(stop) is not int or not -10**12 <= start < stop <= 10**12:
        raise WindowError('invalid station window')
    if type(rate) is not int or not 1 <= rate <= 48_000:
        raise WindowError('invalid excerpt rate')
    selected = StationWindow(start, stop, rate)
    if selected.seconds > MAX_SECONDS or selected.frames > MAX_FRAMES:
        raise WindowError('window is too long for an excerpt')
    return selected


def frame_bounds(window, offset):
    lower, upper = station_to_source(window.bounds, offset)
    return lower * window.rate, upper * window.rate


def selected_seconds(strips, window, offset):
    lower, upper = frame_bounds(window, offset)
    index = bisect_right(strips, lower, key=lambda part: part.stop)
    for index in range(index, len(strips)):
        part = strips[index]
        if part.start >= upper:
            break
        start = max(lower, part.start)
        stop = min(upper, part.stop)
        for tick in range(start, stop, window.rate):
            relative = tick - part.start
            yield tick // window.rate + offset, part.samples[relative:relative + window.rate]


def envelope(selected, data):
    result = []
    for second in range(*selected.bounds):
        samples = data.get(second)
        if samples is None:
            result.append({'second': second, 'status': 'absent'})
        else:
            result.append({'second': second, 'low': min(samples), 'high': max(samples)})
    return result


def guide(selected, offset, data):
    first, _ = frame_bounds(selected, offset)
    result = []
    for index, second in enumerate(range(*selected.bounds)):
        frame = first + index * selected.rate
        row = TimelineGuide(second, frame, frame + selected.rate, index, second in data)
        result.append(row.describe())
    return result


def empty_runs(requested, data):
    start, stop = requested
    gaps = []
    opened = None
    for second in range(start, stop):
        if second not in data and opened is None:
            opened = second
        elif second in data and opened is not None:
            gaps.append([opened, second])
            opened = None
    if opened is not None:
        gaps.append([opened, stop])
    return gaps


def edges(data, selected):
    """Show the nearest captured bounds and how much of the request is unsupported."""
    lower, upper = selected.bounds
    if not data:
        return {'source_extent': None, 'missing_head': selected.seconds, 'missing_tail': 0}
    first = min(data)
    last = max(data) + 1
    return {
        'source_extent': [first, last],
        'missing_head': first - lower,
        'missing_tail': upper - last,
    }
