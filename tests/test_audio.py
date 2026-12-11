import base64
import hashlib
import io
import struct
import unittest
import wave

from baytape.audio.contracts import AudioError
from baytape.audio.service import encode, inspect, raw, seconds


class TestAudio(unittest.TestCase):
    def test_export_is_pcm_with_original_signed_frames(self):
        content = raw(encode([[-32768, -250], [0, 300]], 2))
        with wave.open(io.BytesIO(content), 'rb') as stream:
            self.assertEqual((stream.getnchannels(), stream.getsampwidth(), stream.getframerate()), (1, 2, 2))
            self.assertEqual(struct.unpack('<4h', stream.readframes(4)), (-32768, -250, 0, 300))

    def test_digest_and_peak_bind_the_bytes_consumed(self):
        transport = encode([[0, -32768, 2]], 3)
        report = inspect(transport)
        self.assertEqual(report.frame_count, 3)
        self.assertEqual((report.nonzero, report.peak), (2, 32768))
        self.assertEqual(hashlib.sha256(raw(transport, report.sha256)).hexdigest(), report.sha256)
        with self.assertRaisesRegex(AudioError, 'checksum'):
            raw(transport, '0' * 64)

    def test_chunking_pcm_does_not_change_wav_bytes(self):
        signal = [-2, 100, 32767, -32768, 0] * 1700
        cuts = [signal[:1], signal[1:8194], signal[8194:]]
        self.assertEqual(encode(cuts, 8000), encode([signal], 8000))

    def test_zero_frames_still_form_wav_header(self):
        empty = inspect(encode([], 2))
        self.assertEqual((empty.frame_count, empty.peak, empty.nonzero), (0, 0, 0))

    def test_truncated_frames_and_invalid_encoding_are_reported(self):
        wav = raw(encode([[80, 61]], 1))
        with self.assertRaisesRegex(AudioError, 'PCM'):
            inspect(base64.b64encode(wav[:-1]))
        with self.assertRaisesRegex(AudioError, 'encoding'):
            inspect('%%%%')

    def test_seconds_reports_subsecond_tail(self):
        self.assertEqual(seconds(encode([[1, 1, 1, 2, 2]], 2)), (2, 1))

    def test_invalid_rate_and_out_of_range_frame_rejected(self):
        with self.assertRaisesRegex(AudioError, 'rate'):
            encode([[1]], 0)
        with self.assertRaisesRegex(AudioError, 'int16'):
            encode([[65535]], 2)
