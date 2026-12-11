import base64
import binascii
import io
import struct
import wave

from .contracts import AudioError


CHUNK = 8192
MAX_ENCODED = 8_000_000


def raw_audio(text):
    if not isinstance(text, (str, bytes)) or len(text) > MAX_ENCODED:
        raise AudioError('invalid WAV transport size')
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as error:
        raise AudioError('invalid WAV transport encoding') from error


def create_wav(blocks, rate):
    if type(rate) is not int or not 1 <= rate <= 48_000:
        raise AudioError('invalid WAV rate')
    output = io.BytesIO()
    with wave.open(output, 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        for block in blocks:
            for start in range(0, len(block), CHUNK):
                group = block[start:start + CHUNK]
                try:
                    stream.writeframesraw(struct.pack(f'<{len(group)}h', *group))
                except struct.error as error:
                    raise AudioError('sample outside int16 range') from error
    return output.getvalue()


def pcm_stream(raw):
    try:
        stream = wave.open(io.BytesIO(raw), 'rb')
    except (wave.Error, EOFError, struct.error) as error:
        raise AudioError('malformed WAV') from error
    if stream.getnchannels() != 1 or stream.getsampwidth() != 2 or stream.getcomptype() != 'NONE':
        stream.close()
        raise AudioError('expected mono signed 16-bit PCM WAV')
    return stream


def blocks(stream):
    remain = stream.getnframes()
    while remain:
        portion = stream.readframes(min(remain, CHUNK))
        if not portion or len(portion) % 2:
            raise AudioError('incomplete PCM frame data')
        remain -= len(portion) // 2
        if remain < 0:
            raise AudioError('PCM data exceeds frame count')
        yield (value for (value,) in struct.iter_unpack('<h', portion))


def seek(stream, frame):
    if type(frame) is not int or not 0 <= frame <= stream.getnframes():
        raise AudioError('WAV frame cursor outside stream')
    stream.setpos(frame)


def segment(stream, frames):
    if type(frames) is not int or frames < 0:
        raise AudioError('invalid frame extent')
    data = stream.readframes(frames)
    if len(data) != frames * 2:
        raise AudioError('incomplete PCM frame data')
    return [sample for (sample,) in struct.iter_unpack('<h', data)]
