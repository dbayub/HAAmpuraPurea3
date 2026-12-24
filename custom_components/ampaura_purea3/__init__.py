"""Ampaura Purea 3 integration."""

from __future__ import annotations

from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady

from .const import CONF_DEVICE_ID, CONF_TOPIC_GROUP, DOMAIN, PLATFORMS
from .coordinator import AmpauraCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up an Ampaura Purea 3 from a config entry."""
    if CONF_DEVICE_ID not in entry.data or CONF_TOPIC_GROUP not in entry.data:
        raise ConfigEntryError(
            "This Bluetooth entry must be removed and re-added with its MQTT topic identifiers"
        )
    if not await mqtt.async_wait_for_mqtt_client(hass):
        raise ConfigEntryNotReady("Configure the MQTT integration and broker first")

    coordinator = AmpauraCoordinator(hass, entry)
    await coordinator.async_start()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    forwarded = False
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        forwarded = True
    finally:
        if not forwarded:
            coordinator.async_shutdown()
            hass.data[DOMAIN].pop(entry.entry_id)
            if not hass.data[DOMAIN]:
                hass.data.pop(DOMAIN)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload an Ampaura Purea 3 config entry."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False

    coordinator: AmpauraCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
    coordinator.async_shutdown()
    if not hass.data[DOMAIN]:
        hass.data.pop(DOMAIN)
    return True
