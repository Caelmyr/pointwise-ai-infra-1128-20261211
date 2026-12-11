from .contracts import ClockReport
from .estimate import (estimate, marker_spacing, missing_sides, observation_extent,
                       outside_markers, readings, reference_margins, resolve, require_unique)


def inspect(markers, current):
    observations = readings(markers)
    solution = resolve(markers)
    if current.offset is not None and solution.status == 'unique':
        outside = missing_sides(current, observations)
    else:
        outside = outside_markers(solution, observations)
    details = ClockReport(current, observations, outside)
    report = dict(details.describe(), station_spacing=marker_spacing(markers),
                  extent=observation_extent(markers), margins=reference_margins(current, observations),
                  translated=translate_margins(markers, current.offset))
    if markers:
        # Additive evidence classification; the empty-marker report keeps the
        # historical exact shape ({offset: None, marker_count: 0, ...}).
        report['status'] = solution.status
        report['feasible_offset'] = solution.describe()['feasible_offset']
        report['resolution'] = solution.describe()
    return report


def diagnose(markers):
    """Operator diagnosis: the legacy clock report plus explicit evidence state."""
    marks = tuple(markers)
    report = inspect(marks, estimate(marks))
    solution = resolve(marks)
    report['status'] = solution.status
    report['clock_status'] = solution.status
    report['feasible_offset'] = solution.describe()['feasible_offset']
    report['resolution'] = solution.describe()
    return report


def clock_summary(markers):
    observed = tuple(markers)
    return inspect(observed, estimate(observed))


def station_to_source(positions, offset):
    if offset is None:
        raise ValueError('station clock has no observations')
    start, stop = positions
    if stop < start:
        raise ValueError('station window is out of order')
    return start - offset, stop - offset


def source_to_station(positions, offset):
    if offset is None:
        raise ValueError('station clock has no observations')
    start, stop = positions
    if stop < start:
        raise ValueError('recorder coverage is out of order')
    return start + offset, stop + offset


__all__ = ['estimate', 'inspect', 'diagnose', 'clock_summary', 'resolve', 'require_unique',
           'station_to_source', 'source_to_station']


def coverage_report(source_intervals, offset):
    """Show accessible clock axes without inventing a station match."""
    accessible = []
    uncovered = []
    previous_end = None
    for start, stop in source_intervals:
        if start >= stop or (previous_end is not None and start <= previous_end):
            raise ValueError('recorder intervals must be sorted and coalesced')
        if offset is not None:
            accessible.append(source_to_station((start, stop), offset))
            if previous_end is not None:
                uncovered.append(source_to_station((previous_end, start), offset))
        previous_end = stop
    return {
        'station_intervals': accessible,
        'station_internal_gaps': uncovered,
        'mapped': offset is not None,
    }


def translate_margins(observations, offset):
    """Track feasible recorder coordinates for each independent station observation."""
    if offset is None:
        return []
    return [
        {
            'name': mark.name,
            'recorder_tick': mark.tick,
            'station_tick': mark.tick + offset,
            'in_observation': mark.earliest <= mark.tick + offset <= mark.latest,
        }
        for mark in observations
    ]
