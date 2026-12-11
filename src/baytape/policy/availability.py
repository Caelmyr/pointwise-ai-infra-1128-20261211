from bisect import bisect_right


def union(intervals):
    """Closed-open station ranges joined for displays and range lookup."""
    result = []
    for start, stop in sorted(intervals):
        if stop <= start:
            raise ValueError('restriction end must follow start')
        if result and start <= result[-1][1]:
            result[-1] = result[-1][0], max(result[-1][1], stop)
        else:
            result.append((start, stop))
    return tuple(result)


def contains(intervals, second):
    index = bisect_right(intervals, second, key=lambda interval: interval[0]) - 1
    return index >= 0 and second < intervals[index][1]


def clip(intervals, bounds):
    start, stop = bounds
    return [(max(start, lower), min(stop, upper)) for lower, upper in intervals
            if lower < stop and start < upper]


def spans(seconds):
    """Compact an ordered list into station clock intervals."""
    ranges = []
    for second in seconds:
        if ranges and second == ranges[-1][1]:
            ranges[-1] = (ranges[-1][0], second + 1)
        elif not ranges or second >= ranges[-1][1]:
            ranges.append((second, second + 1))
        else:
            raise ValueError('positions must be ordered and distinct')
    return ranges


def outside(intervals, bounds):
    """Subtract merged exclusions from a single requested interval."""
    start, stop = bounds
    cursor = start
    remaining = []
    for lower, upper in clip(intervals, bounds):
        if cursor < lower:
            remaining.append((cursor, lower))
        cursor = max(cursor, upper)
    if cursor < stop:
        remaining.append((cursor, stop))
    return remaining


def overlaps(left, right):
    """Intersect two sorted, disjoint station schedules."""
    a = iter(left)
    b = iter(right)
    first = next(a, None)
    second = next(b, None)
    while first is not None and second is not None:
        start = max(first[0], second[0])
        stop = min(first[1], second[1])
        if start < stop:
            yield start, stop
        if first[1] < second[1]:
            first = next(a, None)
        else:
            second = next(b, None)
