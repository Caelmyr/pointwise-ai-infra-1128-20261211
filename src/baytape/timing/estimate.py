from itertools import pairwise

from .contracts import Estimate, OffsetReading


def readings(markers):
    observations = []
    for mark in markers:
        observations.append(OffsetReading(mark.name, mark.earliest - mark.tick, mark.latest - mark.tick))
    return tuple(observations)


def to_nearest(numerator, denominator):
    """Round an exact signed rational to even, keeping station time integral."""
    lower, remainder = divmod(numerator, denominator)
    doubled = remainder * 2
    if doubled < denominator:
        return lower
    if doubled > denominator:
        return lower + 1
    return lower + (lower % 2)


def estimate(markers):
    observations = readings(markers)
    if not observations:
        return Estimate(None, 0)
    total = sum(obs.lower + obs.upper for obs in observations)
    count = len(observations)
    return Estimate(to_nearest(total, count * 2), count)


def missing_sides(estimate, observations):
    if estimate.offset is None:
        return ()
    return tuple(obs.name for obs in observations if not obs.lower <= estimate.offset <= obs.upper)


def marker_spacing(markers):
    by_position = sorted(markers, key=lambda mark: (mark.tick, mark.name))
    report = []
    for earlier, later in pairwise(by_position):
        source_gap = later.tick - earlier.tick
        smallest = later.earliest - earlier.latest
        largest = later.latest - earlier.earliest
        report.append({'from': earlier.name, 'to': later.name,
                       'source_gap': source_gap, 'station_gap': [smallest, largest]})
    return report


def reference_margins(outcome, observations):
    """Report each bound's signed distance from the current point estimate."""
    if outcome.offset is None:
        return []
    margins = []
    for obs in observations:
        before = outcome.offset - obs.lower
        after = obs.upper - outcome.offset
        margins.append({
            'name': obs.name,
            'lower_margin': before,
            'upper_margin': after,
            'outside_by': max(-before, -after, 0),
        })
    return margins


def observation_extent(markers):
    if not markers:
        return {'recorder': None, 'station': None, 'station_span': None, 'recorder_span': None}
    earliest_station = min(mark.earliest for mark in markers)
    latest_station = max(mark.latest for mark in markers)
    earliest_recorder = min(mark.tick for mark in markers)
    latest_recorder = max(mark.tick for mark in markers)
    return {
        'recorder': [earliest_recorder, latest_recorder],
        'station': [earliest_station, latest_station],
        'station_span': latest_station - earliest_station,
        'recorder_span': latest_recorder - earliest_recorder,
    }
