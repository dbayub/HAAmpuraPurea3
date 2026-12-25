"""Tests for capture-backed Ampaura protocol helpers."""

import importlib.util
import json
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
extract_serial = _PROTOCOL.extract_serial
parse_nova_message = _PROTOCOL.parse_nova_message
valid_topic_component = _PROTOCOL.valid_topic_component


class ProtocolTests(unittest.TestCase):
    """Verify the observed query and identity parsing."""

    def test_topic_components_reject_wildcards_and_separators(self) -> None:
        self.assertTrue(valid_topic_component("24902A500000087"))
        for value in ("", "a/b", "+", "#", " space", "a" * 129):
            with self.subTest(value=value):
                self.assertFalse(valid_topic_component(value))

    def test_setup_description_has_no_topic_placeholder_tags(self) -> None:
        component = _PROTOCOL_PATH.parent
        for path in (component / "strings.json", component / "translations" / "en.json"):
            with self.subTest(path=path):
                translations = json.loads(path.read_text(encoding="utf-8"))
                description = translations["config"]["step"]["user"]["description"]
                self.assertNotIn("<", description)
                self.assertNotIn(">", description)

    def test_extract_serial_from_notification(self) -> None:
        notification = b"\x00NOVA\x00AMP24902000087\x00"

        self.assertEqual(extract_serial(notification), "AMP24902000087")

    def test_ignores_non_serial_values(self) -> None:
        self.assertIsNone(extract_serial(b"NOVA\x00status\x00"))

    def test_parse_periodic_state_of_charge_record(self) -> None:
        body = bytes.fromhex("00 80 01 00 00 00 00 00")
        body += bytes.fromhex("05 00 ff 00 00 00 16 00 62 02") + bytes(20)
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
        self.assertEqual(message.battery_percentage, 61.0)
        self.assertTrue(message.complete)

    def test_parse_truncated_record_without_discarding_complete_records(self) -> None:
        body = bytes.fromhex("00 80 01 00 00 00 00 00")
        body += bytes.fromhex("05 00 ff 00 00 00 16 00 58 02") + bytes(20)
        body += bytes.fromhex("07 00 ff 00 00 00 b8 00")
        frame = bytearray(b"NOVA\x00\x01\x02\x00")
        frame.extend(bytes.fromhex("00 00 40 00 00 00 00 00"))
        frame.extend((len(body) + 2).to_bytes(2, "little"))
        frame.extend(bytes.fromhex("00 00 00 00 01 00"))
        frame.extend(body)

        message = parse_nova_message(bytes(frame))

        self.assertEqual(message.battery_percentage, 60.0)
        self.assertFalse(message.complete)

    def test_charge_requires_telemetry_record_and_valid_range(self) -> None:
        record = _PROTOCOL.NovaRecord
        message = _PROTOCOL.NovaMessage
        valid = b"\xff\x00\x00\x00"
        for raw, expected in ((0, 0), (1, 0.1), (1000, 100), (1001, None)):
            with self.subTest(raw=raw):
                item = record(5, valid, raw.to_bytes(2, "little") + bytes(20))
                self.assertEqual(
                    message(2, 0, bytes(8), (item,), True).battery_percentage,
                    expected,
                )
        for item in (
            record(15, valid, b"\x64"),
            record(5, valid, bytes(21)),
            record(5, b"\xff\x80\x00\x00", bytes(22)),
        ):
            self.assertIsNone(
                message(2, 0, bytes(8), (item,), True).battery_percentage
            )
        item = record(5, valid, bytes(22))
        self.assertIsNone(
            message(1, 0, bytes(8), (item,), True).battery_percentage
        )

    def test_solar_power_record(self) -> None:
        record = _PROTOCOL.NovaRecord
        message = _PROTOCOL.NovaMessage
        metadata = b"\xff\x00\x00\x00"
        for watts in (0, 508, 511):
            with self.subTest(watts=watts):
                data = bytes(7) + watts.to_bytes(2, "little") + bytes(45)
                item = record(0x23, metadata, data)
                self.assertEqual(
                    message(2, 0, bytes(8), (item,), True).solar_power, watts
                )
        for item in (
            record(0x23, metadata, bytes(53)),
            record(0x23, b"\xff\x80\x00\x00", bytes(54)),
            record(0x22, metadata, bytes(54)),
        ):
            self.assertIsNone(message(2, 0, bytes(8), (item,), True).solar_power)
        item = record(0x23, metadata, bytes(54))
        self.assertIsNone(message(1, 0, bytes(8), (item,), True).solar_power)

    def test_rejects_mismatched_message_length(self) -> None:
        with self.assertRaises(ValueError):
            parse_nova_message(b"NOVA" + bytes(28))

    def test_build_output_command_matches_captured_layout(self) -> None:
        command = _PROTOCOL.build_output_command(
            0x0F, bytes.fromhex("6b 9b 8d 19"), bytes.fromhex("37 dc 1c")
        )
        self.assertEqual(
            command,
            bytes.fromhex(
                "4e4f564100010100000002000000000013006b9b8d1937dc1c7f"
                "0100000000000a00ff80000001000f"
            ),
        )
        message = parse_nova_message(command)
        self.assertEqual(message.records[0].value, b"\x0f")


if __name__ == "__main__":
    unittest.main()
