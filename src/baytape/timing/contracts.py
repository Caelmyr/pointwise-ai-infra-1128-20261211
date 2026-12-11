from dataclasses import dataclass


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
class ClockReport:
    estimate: Estimate
    readings: tuple[OffsetReading, ...]
    outside: tuple[str, ...]

    def describe(self):
        return dict(self.estimate.describe(), observations=[
            {'name': row.name, 'offset_interval': [row.lower, row.upper], 'width': row.width}
            for row in self.readings
        ], outside=list(self.outside))
