from dataclasses import dataclass


class ClockEvidenceError(ValueError):
    """The marker evidence does not uniquely establish one station/recorder clock."""


class ClockStatus:
    UNOBSERVED = 'unobserved'      # 这卷没有任何标记，无法对时
    UNIQUE = 'unique'              # 所有标记的可行钟差交集恰为一个整数秒
    AMBIGUOUS = 'ambiguous'        # 交集仍含多个整数秒，存在多种解释
    CONFLICT = 'conflict'          # 交集为空，标记证据互相冲突


@dataclass(frozen=True)
class Estimate:
    offset: int | None
    count: int

    def describe(self):
        return {'offset': self.offset, 'marker_count': self.count}


@dataclass(frozen=True)
class OffsetReading:
    name: str
    lower: int
    upper: int

    @property
    def width(self):
        return self.upper - self.lower


@dataclass(frozen=True)
class ClockSolution:
    """Common integer clock offset implied by every marker in one tape."""

    status: str
    offset: int | None
    feasible_lower: int | None
    feasible_upper: int | None
    marker_count: int
    candidate_count: int
    message: str

    def describe(self):
        return {
            'status': self.status,
            'usable_for_outbound': self.status == ClockStatus.UNIQUE,
            'offset': self.offset,
            'feasible_offset': (
                [self.feasible_lower, self.feasible_upper]
                if self.feasible_lower is not None and self.feasible_upper is not None
                and self.feasible_lower <= self.feasible_upper else None
            ),
            'bounds': (
                [self.feasible_lower, self.feasible_upper]
                if self.feasible_lower is not None and self.feasible_upper is not None else None
            ),
            'candidate_count': self.candidate_count,
            'marker_count': self.marker_count,
            'rule': 'offset = station_second - recorder_tick; the outbound clock must belong '
                   'to every marker interval [earliest - tick, latest - tick], endpoints included',
            'message': self.message,
        }


@dataclass(frozen=True)
class ClockReport:
    estimate: Estimate
    readings: tuple[OffsetReading, ...]
    outside: tuple[str, ...]

    def describe(self):
        return dict(self.estimate.describe(), observations=[
            {'name': row.name, 'offset_interval': [row.lower, row.upper], 'width': row.width}
            for row in self.readings
        ], outside=list(self.outside))
