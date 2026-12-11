from ..audio.service import encode
from .selection import edges, empty_runs, envelope, frame_bounds, guide, request, selected_seconds


def assemble(strips, offset, requested, rate, restricted):
    selected = request(requested, rate)
    lookup = dict(selected_seconds(strips, selected, offset))
    positions = list(range(*selected.bounds))
    holes = [second for second in positions if second not in lookup]
    silence = (0,) * rate
    wav = encode((lookup.get(second, silence) for second in positions), rate)
    return {'requested': list(selected.bounds), 'positions': positions, 'holes': holes, 'wav': wav}


def preview_levels(strips, offset, requested, rate):
    selected = request(requested, rate)
    lookup = dict(selected_seconds(strips, selected, offset))
    return {'requested': list(selected.bounds), 'frame_bounds': list(frame_bounds(selected, offset)),
            'levels': envelope(selected, lookup), 'guide': guide(selected, offset, lookup),
            'gaps': empty_runs(selected.bounds, lookup), 'edges': edges(lookup, selected)}


def describe(asset):
    positions = asset['positions']
    holes = set(asset['holes'])
    return {'requested_seconds': asset['requested'][1] - asset['requested'][0],
            'written_seconds': len(positions), 'source_seconds': sum(second not in holes for second in positions)}


__all__ = ['assemble', 'preview_levels', 'describe', 'request']


def inspect_extent(asset, rate, frame_count):
    selected = request(asset['requested'], rate)
    positions = asset['positions']
    expected = len(positions) * rate
    if expected != frame_count:
        raise ValueError('WAV frame count does not match excerpt timeline')
    if positions and (positions[0] < selected.start or positions[-1] >= selected.stop):
        raise ValueError('excerpt escapes requested station window')
    return {'duration_seconds': len(positions), 'frame_count': expected, 'frame_rate': selected.rate}


def alignment_for_seconds(asset, rate):
    """Coordinates of each disjoint portion in the WAV and on the station clock."""
    ranges = []
    for index, second in enumerate(asset['positions']):
        frame = index * rate
        if ranges and ranges[-1]['station'][1] == second:
            ranges[-1]['station'][1] += 1
            ranges[-1]['frames'][1] += rate
        else:
            ranges.append({'station': [second, second + 1], 'frames': [frame, frame + rate]})
    return ranges
