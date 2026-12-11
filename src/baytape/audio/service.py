import base64
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile

from .contracts import AudioError, AudioInfo, Envelope
from .wavfile import blocks, create_wav, pcm_stream, raw_audio, seek, segment


def encode(blocks, rate):
    return base64.b64encode(create_wav(blocks, rate)).decode('ascii')


def inspect(text):
    raw = raw_audio(text)
    peak = 0
    nonzero = 0
    with pcm_stream(raw) as stream:
        rate = stream.getframerate()
        frame_count = stream.getnframes()
        for block in blocks(stream):
            for value in block:
                nonzero += value != 0
                peak = max(peak, abs(value))
    return AudioInfo(rate, frame_count, len(raw), hashlib.sha256(raw).hexdigest(), peak, nonzero)


def raw(text, sha256=None):
    data = raw_audio(text)
    if sha256 is not None and hashlib.sha256(data).hexdigest() != sha256:
        raise AudioError('stored WAV checksum mismatch')
    return data


def seconds(text):
    with pcm_stream(raw_audio(text)) as stream:
        return divmod(stream.getnframes(), stream.getframerate())


__all__ = ['encode', 'inspect', 'raw', 'seconds']


def waveform(text, start, stop, step):
    """Summarize a selected range of an encoded asset for the listening desk."""
    if type(step) is not int or not 1 <= step <= 48000:
        raise AudioError('invalid waveform bucket size')
    if type(start) is not int or type(stop) is not int or not 0 <= start <= stop:
        raise AudioError('invalid waveform frame extent')
    if (stop - start + step - 1) // step > 600:
        raise AudioError('requested waveform has too many buckets')
    response = []
    with pcm_stream(raw_audio(text)) as stream:
        if stop > stream.getnframes():
            raise AudioError('waveform ends beyond issued WAV')
        seek(stream, start)
        for first in range(start, stop, step):
            end = min(first + step, stop)
            values = segment(stream, end - first)
            low = min(values)
            high = max(values)
            nonzero = sum(value != 0 for value in values)
            summary = Envelope(step, first, end, max(abs(low), abs(high)), low, high, nonzero)
            response.append(summary.describe())
    return response


def verify(text, summary):
    """Check persisted identifying information before giving bytes to a consumer."""
    data = raw(text, summary['sha256'])
    if len(data) != summary['bytes']:
        raise AudioError('stored byte count does not match WAV')
    with pcm_stream(data) as stream:
        if stream.getframerate() != summary['rate']:
            raise AudioError('stored sampling rate does not match WAV')
        if stream.getnframes() != summary['frame_count']:
            raise AudioError('stored frame count does not match WAV')
    return data


def verify_export(text, summary, destination):
    """Validate the receipt and use an atomic rename for a complete local export."""
    content = verify(text, summary)
    companion = None
    try:
        with NamedTemporaryFile(dir=destination.parent, suffix='.wav.part', delete=False) as handle:
            companion = Path(handle.name)
            handle.write(content)
        companion.replace(destination)
    finally:
        if companion is not None:
            companion.unlink(missing_ok=True)
    return len(content)
