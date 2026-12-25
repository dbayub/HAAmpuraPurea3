"""Small, capture-backed pieces of the Purea 3 NOVA protocol."""

from __future__ import annotations

import re
from dataclasses import dataclass

_SERIAL_PATTERN = re.compile(rb"\bAMP[A-Z0-9]{6,20}\b")
_TOPIC_COMPONENT_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,128}")


def valid_topic_component(value: str) -> bool:
    """Reject MQTT wildcards and topic separators in a device identifier."""
    return _TOPIC_COMPONENT_PATTERN.fullmatch(value) is not None


@dataclass(frozen=True)
class NovaRecord:
    """A record decoded from a NOVA message body."""

    tag: int
    metadata: bytes
    value: bytes


@dataclass(frozen=True)
class NovaMessage:
    """A NOVA frame and the complete records available in its body."""

    frame_type: int
    sequence: int
    subheader: bytes
    records: tuple[NovaRecord, ...]
    complete: bool

    @property
    def battery_percentage(self) -> float | None:
        """Return the observed state of charge, in tenths of a percent."""
        if self.frame_type != 2:
            return None
        for record in reversed(self.records):
            if (
                record.tag == 0x05
                and record.metadata == b"\xff\x00\x00\x00"
                and len(record.value) == 22
            ):
                tenths = int.from_bytes(record.value[:2], "little")
                if tenths <= 1000:
                    return tenths / 10
        return None

    @property
    def solar_power(self) -> int | None:
        """Return the observed solar input power in watts."""
        if self.frame_type != 2:
            return None
        for record in reversed(self.records):
            if (
                record.tag == 0x23
                and record.metadata == b"\xff\x00\x00\x00"
                and len(record.value) == 54
            ):
                return int.from_bytes(record.value[7:9], "little")
        return None


def parse_nova_message(payload: bytes) -> NovaMessage:
    """Parse a NOVA frame and its length-prefixed records."""
    if len(payload) < 32 or payload[:4] != b"NOVA":
        raise ValueError("Invalid or truncated NOVA frame")

    declared_length = int.from_bytes(payload[16:18], "little")
    if declared_length != len(payload) - 22:
        raise ValueError("NOVA frame length does not match its header")

    records: list[NovaRecord] = []
    offset = 32
    while offset < len(payload):
        if offset + 8 > len(payload):
            break
        tag = int.from_bytes(payload[offset : offset + 2], "little")
        value_length = int.from_bytes(payload[offset + 6 : offset + 8], "little")
        value_start = offset + 8
        value_end = value_start + value_length
        if value_end > len(payload):
            break

        records.append(
            NovaRecord(
                tag=tag,
                metadata=payload[offset + 2 : offset + 6],
                value=payload[value_start:value_end],
            )
        )
        offset = value_end

    return NovaMessage(
        frame_type=payload[6],
        sequence=int.from_bytes(payload[22:24], "little"),
        subheader=payload[24:32],
        records=tuple(records),
        complete=offset == len(payload),
    )


def extract_serial(payload: bytes) -> str | None:
    """Extract the appliance serial visible in captured NOVA notifications."""
    match = _SERIAL_PATTERN.search(payload)
    if match is None:
        return None
    return match.group().decode("ascii")


def build_output_command(state: int, header_field: bytes, request_id: bytes) -> bytes:
    """Build the captured output-state command format."""
    if not 0 <= state <= 0xFF or len(header_field) != 4 or len(request_id) != 3:
        raise ValueError("Invalid output command fields")
    return (
        bytes.fromhex("4e 4f 56 41 00 01 01 00 00 00 02 00 00 00 00 00 13 00")
        + header_field
        + request_id
        + bytes.fromhex("7f 01 00 00 00 00 00 0a 00 ff 80 00 00 01 00")
        + bytes([state])
    )
