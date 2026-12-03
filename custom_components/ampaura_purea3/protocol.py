"""Small, capture-backed pieces of the Purea 3 Bluetooth protocol."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Read-only NOVA request observed before the device's initial information reply.
DEVICE_INFO_REQUEST = bytes.fromhex(
    "4e4f5641 0001 01 00000004 00000001 002a 0023528e931a "
    "000100010000000000 "
    "0400ff0000000000 2000ff0000000000 0100ff0000000000 0600ff0000000000"
)

_SERIAL_PATTERN = re.compile(rb"\bAMP[A-Z0-9]{6,20}\b")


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
    def battery_percentage(self) -> int | None:
        """Return the validated state-of-charge record, when present."""
        for record in reversed(self.records):
            if record.tag == 0x0F and len(record.value) == 1:
                percentage = record.value[0]
                if percentage <= 100:
                    return percentage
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
