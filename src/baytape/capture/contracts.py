from dataclasses import dataclass


@dataclass(frozen=True)
class Marker:
    name: str
    tick: int
    earliest: int
    latest: int


@dataclass(frozen=True)
class Strip:
    start: int
    samples: tuple[int, ...]

    @property
    def stop(self):
        return self.start + len(self.samples)


@dataclass(frozen=True)
class Recorder:
    tape: str
    rate: int
    markers: tuple[Marker, ...]
    restricted: tuple[tuple[int, int], ...]


class CaptureError(ValueError):
    """Invalid source material or recorder settings."""
