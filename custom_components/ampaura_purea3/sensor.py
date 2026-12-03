"""Sensors for Ampaura Purea 3."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import AmpauraCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Purea 3 sensors."""
    coordinator: AmpauraCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            AmpauraSerialSensor(coordinator, entry),
            AmpauraBatteryLevelSensor(coordinator, entry),
        ]
    )


class AmpauraSerialSensor(CoordinatorEntity[AmpauraCoordinator], SensorEntity):
    """Expose the serial number decoded from a NOVA notification."""

    _attr_has_entity_name = True
    _attr_name = "Serial number"
    _attr_translation_key = "serial_number"

    def __init__(
        self, coordinator: AmpauraCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = entry.data[CONF_ADDRESS].replace(":", "").lower()
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._attr_unique_id)},
            manufacturer="Ampaura",
            model="Purea 3",
            name=entry.title,
            serial_number=coordinator.data.serial,
        )
        self._attr_extra_state_attributes = {
            "last_notification_length": coordinator.data.notification_length,
        }

    @property
    def native_value(self) -> str | None:
        """Return the serial number."""
        return self.coordinator.data.serial

    def _handle_coordinator_update(self) -> None:
        """Refresh entity metadata when a notification arrives."""
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._attr_unique_id)},
            manufacturer="Ampaura",
            model="Purea 3",
            name=self.coordinator.name,
            serial_number=self.coordinator.data.serial,
        )
        self._attr_extra_state_attributes = {
            "last_notification_length": self.coordinator.data.notification_length,
        }
        super()._handle_coordinator_update()


class AmpauraBatteryLevelSensor(
    CoordinatorEntity[AmpauraCoordinator], SensorEntity
):
    """Expose the validated state-of-charge percentage."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_has_entity_name = True
    _attr_name = "Battery level"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "battery_level"

    def __init__(
        self, coordinator: AmpauraCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        address = entry.data[CONF_ADDRESS].replace(":", "").lower()
        self._attr_unique_id = f"{address}_battery_level"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, address)},
            manufacturer="Ampaura",
            model="Purea 3",
            name=entry.title,
            serial_number=coordinator.data.serial,
        )

    @property
    def native_value(self) -> int | None:
        """Return the battery level."""
        return self.coordinator.data.battery_percentage
