from .contracts import ClockReport
from .estimate import estimate, marker_spacing, missing_sides, observation_extent, readings, reference_margins


def inspect(markers, current):
    observations = readings(markers)
    details = ClockReport(current, observations, missing_sides(current, observations))
    return dict(details.describe(), station_spacing=marker_spacing(markers),
                extent=observation_extent(markers), margins=reference_margins(current, observations),
                translated=translate_margins(markers, current.offset))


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


__all__ = ['estimate', 'inspect', 'clock_summary', 'station_to_source', 'source_to_station']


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
