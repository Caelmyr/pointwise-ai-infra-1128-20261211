from dataclasses import dataclass


@dataclass(frozen=True)
class AudioInfo:
    rate: int
    frame_count: int
    bytes: int
    sha256: str
    peak: int
    nonzero: int

    def describe(self):
        return {'rate': self.rate, 'frame_count': self.frame_count, 'bytes': self.bytes,
                'sha256': self.sha256, 'peak': self.peak, 'nonzero': self.nonzero}


class AudioError(ValueError):
    """Invalid or damaged transport audio."""


@dataclass(frozen=True)
class Envelope:
    bucket_frames: int
    first_frame: int
    last_frame_exclusive: int
    peak: int
    minimum: int
    maximum: int
    nonzero: int

    def describe(self):
        return {'bucket_frames': self.bucket_frames, 'frames': [self.first_frame, self.last_frame_exclusive],
                'peak': self.peak, 'min': self.minimum, 'max': self.maximum, 'nonzero': self.nonzero}
