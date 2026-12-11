from dataclasses import dataclass
from enum import Enum


class Target(str, Enum):
    LISTEN = 'listen'
    OVERLAY = 'overlay'


class PlaybackError(ValueError):
    """The consumer cannot use the issued representation."""


@dataclass(frozen=True)
class Playback:
    target: Target
    start: int
    seconds: int

    def describe(self):
        return {'target': self.target.value, 'start': self.start, 'seconds': self.seconds}


@dataclass(frozen=True)
class ScheduledCoverage:
    capture: tuple[tuple[int, int], ...]
    restricted: tuple[tuple[int, int], ...]
    intersection: tuple[tuple[int, int], ...]

    def describe(self):
        covered = sum(stop - start for start, stop in self.capture)
        restricted_audio = sum(stop - start for start, stop in self.intersection)
        return {
            'covered_seconds': covered,
            'restricted_seconds': sum(stop - start for start, stop in self.restricted),
            'covered_restricted_seconds': restricted_audio,
            'covered_open_seconds': covered - restricted_audio,
            'covered_restricted_spans': list(self.intersection),
        }


@dataclass(frozen=True)
class ConsumerLimits:
    requires_full_window: bool
    requires_contiguous_capture: bool

    def describe(self):
        return {'requires_full_window': self.requires_full_window,
                'requires_contiguous_capture': self.requires_contiguous_capture}
