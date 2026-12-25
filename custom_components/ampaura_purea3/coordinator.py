"""MQTT telemetry handling for Ampaura Purea 3."""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import CONF_DEVICE_ID, CONF_TOPIC_GROUP, DOMAIN
from .protocol import build_output_command, extract_serial, parse_nova_message

_LOGGER = logging.getLogger(__name__)
_STATE_MAX_AGE = 60.0
_COMMAND_TIMEOUT = 40.0


@dataclass(frozen=True)
class ApplianceData:
    """Values decoded from the appliance's MQTT messages."""

    serial: str | None = None
    battery_percentage: float | None = None
    solar_power: int | None = None
    notification_length: int | None = None
    output_state: int | None = None


class AmpauraCoordinator(DataUpdateCoordinator[ApplianceData]):
    """Subscribe to the station's binary MQTT telemetry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(hass, logger=_LOGGER, name=DOMAIN)
        self.topic = f"EMS/{entry.data[CONF_TOPIC_GROUP]}/{entry.data[CONF_DEVICE_ID]}"
        self.command_topic = (
            f"EMS-PUB/{entry.data[CONF_TOPIC_GROUP]}/{entry.data[CONF_DEVICE_ID]}"
        )
        self.name = entry.title
        self.connected = False
        self.data = ApplianceData()
        self._unsubscribe: list[Callable[[], None]] = []
        self._output_updated_at: float | None = None
        self._output_version = 0
        self._connection_generation = 0
        self._cancel_output_expiry: Callable[[], None] | None = None
        self._command_lock = asyncio.Lock()
        self._command_event: asyncio.Event | None = None
        self._request_id: bytes | None = None
        self._acknowledged = False
        self._ack_output_version = 0

    @property
    def output_state_fresh(self) -> bool:
        """Return whether output telemetry is recent enough to control."""
        return (
            self.connected
            and self.data.output_state is not None
            and self._output_updated_at is not None
            and time.monotonic() - self._output_updated_at <= _STATE_MAX_AGE
        )

    async def async_start(self) -> None:
        """Subscribe to MQTT messages and connection status."""
        self._unsubscribe.append(
            mqtt.async_subscribe_connection_status(self.hass, self._connection_changed)
        )
        subscribed = False
        try:
            self._unsubscribe.append(
                await mqtt.async_subscribe(
                    self.hass, self.topic, self._handle_message, qos=1, encoding=None
                )
            )
            subscribed = True
        finally:
            if not subscribed:
                self.async_shutdown()
        self.connected = mqtt.is_connected(self.hass)

    @callback
    def _connection_changed(self, connected: bool) -> None:
        """Reflect the connection to the configured MQTT broker."""
        self.connected = connected
        if not connected:
            self._connection_generation += 1
            self._output_updated_at = None
            if self._cancel_output_expiry is not None:
                self._cancel_output_expiry()
                self._cancel_output_expiry = None
            if self._command_event is not None:
                self._command_event.set()
        self.async_update_listeners()

    @callback
    def _output_expired(self, _now: object) -> None:
        """Invalidate output state when telemetry stops."""
        self._cancel_output_expiry = None
        self._output_updated_at = None
        self.async_update_listeners()

    @callback
    def _handle_message(self, message: mqtt.ReceiveMessage) -> None:
        """Update the confirmed telemetry without storing raw payloads."""
        if not isinstance(message.payload, bytes):
            _LOGGER.warning("Ignoring non-binary MQTT payload on %s", self.topic)
            return
        try:
            nova = parse_nova_message(message.payload)
        except ValueError as err:
            _LOGGER.warning("Ignoring invalid NOVA message on %s: %s", self.topic, err)
            return

        previous = self.data
        output_state = previous.output_state
        for record in nova.records:
            if (
                nova.frame_type == 2
                and not message.retain
                and record.tag == 0x0A
                and record.metadata == b"\xff\x00\x00\x00"
                and len(record.value) == 1
            ):
                output_state = record.value[0]
                self._output_updated_at = time.monotonic()
                self._output_version += 1
                if self._cancel_output_expiry is not None:
                    self._cancel_output_expiry()
                self._cancel_output_expiry = async_call_later(
                    self.hass, _STATE_MAX_AGE, self._output_expired
                )
                if self._command_event is not None:
                    self._command_event.set()
            elif (
                self._request_id is not None
                and not self._acknowledged
                and nova.frame_type == 2
                and not message.retain
                and nova.sequence.to_bytes(2, "little") + nova.subheader[:1]
                == self._request_id
                and nova.subheader[1:2] == b"\xff"
                and record.tag == 0x0A
                and record.metadata == b"\xff\x80\x00\x00"
                and not record.value
            ):
                self._acknowledged = True
                self._ack_output_version = self._output_version
                if self._command_event is not None:
                    self._command_event.set()
        self.async_set_updated_data(
            ApplianceData(
                serial=extract_serial(message.payload) or previous.serial,
                battery_percentage=(
                    nova.battery_percentage
                    if nova.battery_percentage is not None
                    else previous.battery_percentage
                ),
                solar_power=(
                    nova.solar_power
                    if nova.solar_power is not None
                    else previous.solar_power
                ),
                notification_length=len(message.payload),
                output_state=output_state,
            )
        )

    async def async_set_output(self, mask: int, enabled: bool) -> None:
        """Update one output while preserving other freshly reported bits."""
        async with self._command_lock:
            state = self.data.output_state
            if not self.output_state_fresh or state is None:
                raise HomeAssistantError("Recent output telemetry is required before control")
            target = state | mask if enabled else state & ~mask
            if target == state:
                return

            self._request_id = secrets.token_bytes(3)
            self._acknowledged = False
            self._command_event = asyncio.Event()
            connection_generation = self._connection_generation
            confirmed = False
            try:
                await mqtt.async_publish(
                    self.hass,
                    self.command_topic,
                    build_output_command(
                        target, secrets.token_bytes(4), self._request_id
                    ),
                    qos=1,
                    retain=False,
                )
                async with asyncio.timeout(_COMMAND_TIMEOUT):
                    while True:
                        if (
                            not self.connected
                            or self._connection_generation != connection_generation
                        ):
                            raise HomeAssistantError("MQTT disconnected during output command")
                        if (
                            self._acknowledged
                            and self._output_version > self._ack_output_version
                            and self.data.output_state == target
                        ):
                            confirmed = True
                            return
                        await self._command_event.wait()
                        self._command_event.clear()
            except TimeoutError as err:
                raise HomeAssistantError(
                    "Output command was not acknowledged and confirmed by telemetry"
                ) from err
            finally:
                self._request_id = None
                self._command_event = None
                if not confirmed:
                    self._output_updated_at = None
                    self.async_update_listeners()

    @callback
    def async_shutdown(self) -> None:
        """Remove MQTT subscriptions."""
        self.connected = False
        self._output_updated_at = None
        self._connection_generation += 1
        if self._command_event is not None:
            self._command_event.set()
        while self._unsubscribe:
            self._unsubscribe.pop()()
        if self._cancel_output_expiry is not None:
            self._cancel_output_expiry()
            self._cancel_output_expiry = None
