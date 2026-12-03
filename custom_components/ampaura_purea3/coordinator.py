"""Bluetooth connection and data handling for Ampaura Purea 3."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak_retry_connector import establish_connection

from homeassistant.components.bluetooth import async_ble_device_from_address
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .const import DOMAIN
from .protocol import (
    DEVICE_INFO_REQUEST,
    extract_serial,
    parse_nova_message,
)

CHARACTERISTIC_PROPERTIES = {"notify", "indicate"}
WRITE_PROPERTIES = {"write", "write-without-response"}


@dataclass(frozen=True)
class ApplianceData:
    """Values decoded from the appliance's notification."""

    serial: str | None
    battery_percentage: int | None
    notification_length: int


class AmpauraCoordinator(DataUpdateCoordinator[ApplianceData]):
    """Manage a BLE connection and its captured read-only information query."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(hass, logger=logging.getLogger(__name__), name=DOMAIN)
        self.address = entry.data[CONF_ADDRESS]
        self.name = entry.title
        self.client: BleakClient | None = None
        self._characteristic: BleakGATTCharacteristic | None = None
        self._response_received = asyncio.Event()

    async def _async_update_data(self) -> ApplianceData:
        """Connect, subscribe, and request the captured read-only information."""
        if self.client is not None and self.client.is_connected and self.data:
            return self.data

        device = async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )
        if device is None:
            raise ConfigEntryNotReady(
                f"Bluetooth device {self.address} is not available"
            )

        self.client = await establish_connection(BleakClient, device, self.name)
        characteristics = [
            characteristic
            for service in self.client.services
            for characteristic in service.characteristics
            if CHARACTERISTIC_PROPERTIES.intersection(characteristic.properties)
            and WRITE_PROPERTIES.intersection(characteristic.properties)
        ]
        if len(characteristics) != 1:
            await self.client.disconnect()
            self.client = None
            raise UpdateFailed(
                "Expected one writable and notifiable characteristic, "
                f"found {len(characteristics)}"
            )

        self._characteristic = characteristics[0]
        await self.client.start_notify(
            self._characteristic, self._handle_notification
        )
        await self.client.write_gatt_char(
            self._characteristic, DEVICE_INFO_REQUEST, response=True
        )

        try:
            await asyncio.wait_for(self._response_received.wait(), timeout=15)
        except TimeoutError as err:
            await self.client.disconnect()
            self.client = None
            self._characteristic = None
            raise UpdateFailed(
                "The appliance did not reply to its information query"
            ) from err

        assert self.data is not None
        return self.data

    def _handle_notification(
        self, _characteristic: BleakGATTCharacteristic, payload: bytearray
    ) -> None:
        """Store decoded identity and state of charge without raw packet data."""
        notification = bytes(payload)
        try:
            message = parse_nova_message(notification)
        except ValueError as err:
            logging.getLogger(__name__).warning(
                "Ignoring invalid NOVA notification from %s: %s",
                self.address,
                err,
            )
            return

        previous = self.data
        self.async_set_updated_data(
            ApplianceData(
                serial=extract_serial(notification)
                or (previous.serial if previous else None),
                battery_percentage=message.battery_percentage
                if message.battery_percentage is not None
                else (previous.battery_percentage if previous else None),
                notification_length=len(notification),
            )
        )
        self._response_received.set()

    async def async_shutdown(self) -> None:
        """Disconnect from the appliance."""
        if self.client is not None and self.client.is_connected:
            await self.client.disconnect()
        self.client = None
        self._characteristic = None
