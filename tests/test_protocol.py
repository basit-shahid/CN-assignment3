import struct
import unittest

from exam.protocol import FrameDecoder, ProtocolError, encode_message


class FrameDecoderTests(unittest.TestCase):
    def test_one_complete_message(self):
        decoder = FrameDecoder()
        self.assertEqual(decoder.feed(encode_message({"type": "HEARTBEAT"})),
                         [{"type": "HEARTBEAT"}])

    def test_frame_split_across_calls(self):
        frame = encode_message({"type": "LOGIN", "student_id": "s1"})
        decoder = FrameDecoder()
        self.assertEqual(decoder.feed(frame[:3]), [])
        self.assertEqual(decoder.feed(frame[3:]),
                         [{"type": "LOGIN", "student_id": "s1"}])

    def test_multiple_frames_in_one_call(self):
        frames = encode_message({"type": "A"}) + encode_message({"type": "B"})
        self.assertEqual(FrameDecoder().feed(frames), [{"type": "A"}, {"type": "B"}])

    def test_oversized_length_rejected(self):
        decoder = FrameDecoder(max_frame_bytes=8)
        with self.assertRaises(ProtocolError):
            decoder.feed(struct.pack("!I", 9))

    def test_invalid_json_rejected(self):
        body = b"{bad json}"
        frame = struct.pack("!I", len(body)) + body
        with self.assertRaises(ProtocolError):
            FrameDecoder().feed(frame)

    def test_missing_type_rejected(self):
        body = b'{"answer":42}'
        frame = struct.pack("!I", len(body)) + body
        with self.assertRaises(ProtocolError):
            FrameDecoder().feed(frame)


if __name__ == "__main__":
    unittest.main()
