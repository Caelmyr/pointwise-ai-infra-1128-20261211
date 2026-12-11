from .availability import clip, contains, outside, overlaps, spans, union
from .contracts import ConsumerLimits, Playback, PlaybackError, ScheduledCoverage, Target


def play_check(source, target):
    try:
        destination = Target(target)
    except ValueError as error:
        raise PlaybackError('unknown playback target') from error
    positions = source['positions']
    requested = source['requested']
    ranges = stored_timeline(positions, source["holes"], requested)
    if not positions:
        raise PlaybackError('consumer requires a nonempty clip')
    if destination == Target.LISTEN and (source['holes'] or len(ranges) != 1):
        raise PlaybackError('continuous listener requires real audio throughout the clip')
    if destination == Target.OVERLAY and ranges != [tuple(requested)]:
        raise PlaybackError('overlay requires the complete station timeline')
    return Playback(destination, positions[0], len(positions))


def describe(intervals, bounds):
    schedule = union(intervals)
    return {'restricted': clip(schedule, bounds), 'open': outside(schedule, bounds)}


def by_availability(positions, holes):
    missing = set(holes)
    if not missing.issubset(positions):
        raise ValueError('unknown hole position')
    return {'available': spans(second for second in positions if second not in missing),
            'holes': spans(second for second in positions if second in missing)}


__all__ = ['play_check', 'describe', 'by_availability', 'union', 'contains']


def schedule_coverage(intervals, available, bounds):
    """Report the overlap of schedule and intake as an operator-only aggregate."""
    restricted = tuple(clip(union(intervals), bounds))
    capture = tuple(clip(union(available), bounds))
    intersection = tuple(overlaps(restricted, capture))
    return ScheduledCoverage(capture, restricted, intersection).describe()


def stored_timeline(positions, holes, requested):
    if not isinstance(positions, list) or any(type(value) is not int for value in positions):
        raise PlaybackError('invalid timeline positions')
    if not isinstance(holes, list) or any(type(value) is not int for value in holes):
        raise PlaybackError('invalid timeline holes')
    if any(second < requested[0] or second >= requested[1] for second in positions):
        raise PlaybackError('timeline positions outside the requested clock window')
    if len(set(holes)) != len(holes) or not set(holes).issubset(positions):
        raise PlaybackError('timeline hole missing from positions')
    return spans(positions)


def timeline_report(source):
    positions = source['positions']
    holes = source['holes']
    total = stored_timeline(positions, holes, source['requested'])
    absent = spans(sorted(holes))
    return {
        'capture_ranges': outside(absent, total[0]) if len(total) == 1 else [
            present for bounds in total for present in outside(absent, bounds)
        ],
        'gaps': absent,
        'written_ranges': total,
    }


def playback_profiles():
    return {
        Target.OVERLAY.value: ConsumerLimits(True, False).describe(),
        Target.LISTEN.value: ConsumerLimits(False, True).describe(),
    }
