from ..audio.service import encode
from ..policy.availability import clip, contains, union
from .selection import edges, empty_runs, envelope, frame_bounds, guide, request, selected_seconds


def second_state(samples, blocked):
    """Classify one station second for the consumer manifest.

    'audio'/'silence' are genuinely captured PCM (silence is real zero amplitude
    and must stay distinguishable from 'missing' source and 'restricted' policy
    slots, both of which are rendered as zero frames in the full-axis WAV).
    """
    if blocked:
        return 'restricted'
    if samples is None:
        return 'missing'
    return 'silence' if all(value == 0 for value in samples) else 'audio'


def assemble(strips, offset, requested, rate, restricted):
    selected = request(requested, rate)
    lookup = dict(selected_seconds(strips, selected, offset))
    positions = list(range(*selected.bounds))
    holes = [second for second in positions if second not in lookup]
    schedule = union(tuple(tuple(interval) for interval in restricted)) if restricted else ()
    blocked = [second for second in positions if contains(schedule, second)]
    blocked_set = set(blocked)
    silence = (0,) * rate
    blocks = []
    timeline = []
    for index, second in enumerate(positions):
        samples = lookup.get(second)
        state = second_state(samples, second in blocked_set)
        if second in blocked_set or samples is None:
            # Keep the complete requested axis and frame count, but never emit
            # forbidden or absent sound; zero frames are the explicit slot fill.
            blocks.append(silence)
        else:
            blocks.append(tuple(samples))
        source_lower = second - offset
        timeline.append({
            'second': second,
            'status': state,
            'captured': samples is not None,
            'allowed': second not in blocked_set,
            'zero_amplitude': state == 'silence',
            'wav_frames': [index * rate, (index + 1) * rate],
            'source_frames': [source_lower * rate, (source_lower + 1) * rate],
        })
    wav = encode(blocks, rate)
    return {
        'requested': list(selected.bounds),
        'positions': positions,
        'holes': holes,
        'restricted_seconds': blocked,
        'timeline': timeline,
        'wav': wav,
    }


def preview_levels(strips, offset, requested, rate, restricted=()):
    selected = request(requested, rate)
    lookup = dict(selected_seconds(strips, selected, offset))
    schedule = union(tuple(tuple(interval) for interval in restricted)) if restricted else ()
    blocked = [second for second in range(*selected.bounds) if contains(schedule, second)]
    return {'requested': list(selected.bounds), 'frame_bounds': list(frame_bounds(selected, offset)),
            'levels': envelope(selected, lookup), 'guide': guide(selected, offset, lookup),
            'gaps': empty_runs(selected.bounds, lookup), 'edges': edges(lookup, selected),
            'restricted_seconds': blocked,
            'restricted_spans': [list(span) for span in clip(schedule, selected.bounds)]}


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
