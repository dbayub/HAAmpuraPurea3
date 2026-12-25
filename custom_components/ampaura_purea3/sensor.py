"""Sensors for Ampaura Purea 3."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DEVICE_ID, CONF_TOPIC_GROUP, DOMAIN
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
            AmpauraSolarPowerSensor(coordinator, entry),
        ]
    )


class AmpauraSensor(CoordinatorEntity[AmpauraCoordinator], SensorEntity):
    """Common MQTT station sensor."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: AmpauraCoordinator, entry: ConfigEntry, key: str
    ) -> None:
        """Initialize the station identity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._device_id = (
            f"{entry.data[CONF_TOPIC_GROUP]}/{entry.data[CONF_DEVICE_ID]}"
        )

    @property
    def available(self) -> bool:
        """Show the broker connection state, not the station's online state."""
        return super().available and self.coordinator.connected

    @property
    def device_info(self) -> DeviceInfo:
        """Return the station's current identity."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            manufacturer="Ampaura",
            model="Purea 3",
            name=self.coordinator.name,
            serial_number=self.coordinator.data.serial,
        )


class AmpauraSerialSensor(AmpauraSensor):
    """Expose the serial number decoded from a NOVA message."""

    _attr_translation_key = "serial_number"

    def __init__(self, coordinator: AmpauraCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry, "serial_number")

    @property
    def native_value(self) -> str | None:
        """Return the serial number."""
        return self.coordinator.data.serial

    @property
    def extra_state_attributes(self) -> dict[str, int | None]:
        """Return the size of the latest valid message."""
        return {"last_notification_length": self.coordinator.data.notification_length}


class AmpauraBatteryLevelSensor(AmpauraSensor):
    """Expose the observed state-of-charge percentage."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "battery_level"

    def __init__(self, coordinator: AmpauraCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry, "battery_level")

    @property
    def native_value(self) -> float | None:
        """Return the battery level."""
        return self.coordinator.data.battery_percentage


class AmpauraSolarPowerSensor(AmpauraSensor):
    """Expose the observed solar input power."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "solar_power"

    def __init__(self, coordinator: AmpauraCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry, "solar_power")

    @property
    def native_value(self) -> int | None:
        """Return the solar input power in watts."""
        return self.coordinator.data.solar_power
