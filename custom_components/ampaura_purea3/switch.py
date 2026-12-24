"""MQTT output switches for Ampaura Purea 3."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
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
    """Set up the output switches."""
    coordinator: AmpauraCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            AmpauraOutputSwitch(coordinator, entry, "ac", 0x01),
            AmpauraOutputSwitch(coordinator, entry, "dc", 0x0E),
            AmpauraOutputSwitch(coordinator, entry, "usb", 0x70),
        ]
    )


class AmpauraOutputSwitch(CoordinatorEntity[AmpauraCoordinator], SwitchEntity):
    """One output group in the station's shared output state."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: AmpauraCoordinator, entry: ConfigEntry, key: str, mask: int
    ) -> None:
        """Initialize the output identity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._device_id = f"{entry.data[CONF_TOPIC_GROUP]}/{entry.data[CONF_DEVICE_ID]}"
        self._mask = mask

    @property
    def device_info(self) -> DeviceInfo:
        """Associate the switch with the station."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            manufacturer="Ampaura",
            model="Purea 3",
            name=self.coordinator.name,
            serial_number=self.coordinator.data.serial,
        )

    @property
    def available(self) -> bool:
        """Require a broker connection and recent output telemetry."""
        return super().available and self.coordinator.output_state_fresh

    @property
    def is_on(self) -> bool | None:
        """Return the last reported output state."""
        state = self.coordinator.data.output_state
        if state is None or state & self._mask not in (0, self._mask):
            return None
        return state & self._mask == self._mask

    async def async_turn_on(self, **kwargs: object) -> None:
        """Turn this output on."""
        await self.coordinator.async_set_output(self._mask, True)

    async def async_turn_off(self, **kwargs: object) -> None:
        """Turn this output off."""
        await self.coordinator.async_set_output(self._mask, False)
