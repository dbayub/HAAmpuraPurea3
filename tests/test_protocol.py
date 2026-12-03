"""Tests for capture-backed Ampaura protocol helpers."""

import importlib.util
from pathlib import Path
import sys
import unittest

_PROTOCOL_PATH = (
    Path(__file__).parents[1]
    / "custom_components"
    / "ampaura_purea3"
    / "protocol.py"
)
_SPEC = importlib.util.spec_from_file_location("ampaura_protocol", _PROTOCOL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_PROTOCOL = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _PROTOCOL
_SPEC.loader.exec_module(_PROTOCOL)
DEVICE_INFO_REQUEST = _PROTOCOL.DEVICE_INFO_REQUEST
extract_serial = _PROTOCOL.extract_serial
parse_nova_message = _PROTOCOL.parse_nova_message


class ProtocolTests(unittest.TestCase):
    """Verify the observed query and identity parsing."""

    def test_device_info_request_matches_nova_protocol(self) -> None:
        self.assertTrue(DEVICE_INFO_REQUEST.startswith(b"NOVA"))
        self.assertEqual(len(DEVICE_INFO_REQUEST), 64)

    def test_extract_serial_from_notification(self) -> None:
        notification = b"\x00NOVA\x00AMP24902000087\x00"

        self.assertEqual(extract_serial(notification), "AMP24902000087")

    def test_ignores_non_serial_values(self) -> None:
        self.assertIsNone(extract_serial(b"NOVA\x00status\x00"))

    def test_parse_periodic_state_of_charge_record(self) -> None:
        body = bytes.fromhex("00 80 01 00 00 00 00 00")
        body += bytes.fromhex("0f 00 ff 00 00 00 01 00 64")
        body += bytes.fromhex("04 00 ff 00 00 00 0f 00")
        body += b"AMP24902000087\x00"
        frame = bytearray(b"NOVA\x00\x01\x02\x00")
        frame.extend(bytes.fromhex("00 00 40 00 00 00 00 00"))
        frame.extend((len(body) + 2).to_bytes(2, "little"))
        frame.extend(bytes.fromhex("00 00 00 00 01 00"))
        frame.extend(body)

        message = parse_nova_message(bytes(frame))

        self.assertEqual(message.frame_type, 0x02)
        self.assertEqual(message.battery_percentage, 100)
        self.assertTrue(message.complete)

    def test_parse_truncated_record_without_discarding_complete_records(self) -> None:
        body = bytes.fromhex("00 80 01 00 00 00 00 00")
        body += bytes.fromhex("0f 00 ff 00 00 00 01 00 64")
        body += bytes.fromhex("07 00 ff 00 00 00 b8 00")
        frame = bytearray(b"NOVA\x00\x01\x02\x00")
        frame.extend(bytes.fromhex("00 00 40 00 00 00 00 00"))
        frame.extend((len(body) + 2).to_bytes(2, "little"))
        frame.extend(bytes.fromhex("00 00 00 00 01 00"))
        frame.extend(body)

        message = parse_nova_message(bytes(frame))

        self.assertEqual(message.battery_percentage, 100)
        self.assertFalse(message.complete)

    def test_rejects_mismatched_message_length(self) -> None:
        with self.assertRaises(ValueError):
            parse_nova_message(b"NOVA" + bytes(28))


if __name__ == "__main__":
    unittest.main()
