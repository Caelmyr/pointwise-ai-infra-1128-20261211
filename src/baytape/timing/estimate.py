from itertools import pairwise

from .contracts import ClockEvidenceError, ClockStatus, ClockSolution, Estimate, OffsetReading


def readings(markers):
    observations = []
    for mark in markers:
        # Station occurrence is inclusive on both ends, and both clocks step in
        # integer seconds at the same rate inside one tape, so the admissible
        # clock offset is the closed integer interval [earliest - tick, latest - tick].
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


def intersection(observations):
    """Intersection of all closed offset intervals; returns (lower, upper).

    The returned pair may be inverted (lower > upper) when the evidence conflicts.
    """
    if not observations:
        return None
    return max(obs.lower for obs in observations), min(obs.upper for obs in observations)


def resolve(markers):
    """Resolve the one clock correspondence that satisfies every marker."""
    observations = readings(markers)
    count = len(observations)
    if count == 0:
        return ClockSolution(
            ClockStatus.UNOBSERVED, None, None, None, 0, 0,
            '这卷录音没有标记，无法建立采集机秒与站点秒的对应；不能签发需要站点坐标的交接件。')
    lower, upper = intersection(observations)
    if lower > upper:
        return ClockSolution(
            ClockStatus.CONFLICT, None, lower, upper, count, 0,
            f'标记证据冲突：各标记可行钟差区间的交集为空（共同下界 {lower} > 共同上界 {upper}），'
            '没有能同时符合全部标记的钟面，禁止据此裁剪或签发。')
    candidates = upper - lower + 1
    if lower == upper:
        return ClockSolution(
            ClockStatus.UNIQUE, lower, lower, upper, count, 1,
            f'全部 {count} 条标记共同确定唯一整数钟差 offset={lower} 秒（含端点）。')
    return ClockSolution(
        ClockStatus.AMBIGUOUS, None, lower, upper, count, candidates,
        f'证据仍有 {candidates} 种整数钟差解释（offset ∈ [{lower}, {upper}]）；'
        '不能唯一落实原始帧的站点坐标，不得把猜测对齐的声音交出去。')


def estimate(markers):
    """Legacy point estimate: the unique shared offset, or None when unresolved."""
    solution = resolve(markers)
    return Estimate(solution.offset, len(markers))


def require_unique(markers):
    """Return the unique solution or raise before any coordinate-dependent product is built."""
    solution = resolve(markers)
    if solution.status != ClockStatus.UNIQUE:
        raise ClockEvidenceError(solution.message)
    return solution


def missing_sides(estimate, observations):
    if estimate.offset is None:
        return ()
    return tuple(obs.name for obs in observations if not obs.lower <= estimate.offset <= obs.upper)


def outside_markers(solution, observations):
    """Names the report lists as not covered by the resolved clock evidence."""
    if solution.status == ClockStatus.UNIQUE and solution.offset is not None:
        return tuple(obs.name for obs in observations
                     if not obs.lower <= solution.offset <= obs.upper)
    if solution.status == ClockStatus.CONFLICT:
        # No shared clock exists; every reading is part of the contradiction.
        return tuple(obs.name for obs in observations)
    return ()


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
