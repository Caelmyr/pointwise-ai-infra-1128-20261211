from dataclasses import dataclass


MAX_SECONDS = 120
MAX_FRAMES = 1_440_000


class WindowError(ValueError):
    """Invalid or unavailable station excerpt."""


@dataclass(frozen=True)
class StationWindow:
    start: int
    stop: int
    rate: int

    @property
    def seconds(self):
        return self.stop - self.start

    @property
    def bounds(self):
        return self.start, self.stop

    @property
    def frames(self):
        return self.rate * self.seconds


@dataclass(frozen=True)
class TimelineGuide:
    station_second: int
    first_source_frame: int
    last_source_frame_exclusive: int
    index_in_excerpt: int
    capture_present: bool

    def describe(self):
        return {
            'station_second': self.station_second,
            'source_frames': [self.first_source_frame, self.last_source_frame_exclusive],
            'excerpt_index': self.index_in_excerpt,
            'capture_present': self.capture_present,
        }
