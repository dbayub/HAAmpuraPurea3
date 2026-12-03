"""Config flow for Ampaura Purea 3."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import ConfigFlow
from homeassistant.const import CONF_ADDRESS

from .const import DEVICE_NAME_PREFIX, DOMAIN, MANUFACTURER_ID

_ADDRESS_PATTERN = re.compile(r"^(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")


def _is_supported_device(
    name: str | None,
    address: str,
    manufacturer_data: dict[int, bytes],
) -> bool:
    """Match the device signature present in the supplied capture."""
    if name and name.upper().startswith(DEVICE_NAME_PREFIX):
        return True

    payload = manufacturer_data.get(MANUFACTURER_ID)
    if payload is None or not _ADDRESS_PATTERN.fullmatch(address):
        return False

    return payload == bytes.fromhex(address.replace(":", ""))


class AmpauraConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Ampaura Purea 3."""

    VERSION = 1

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> dict[str, Any]:
        """Handle a discovered Bluetooth device."""
        if not _is_supported_device(
            discovery_info.name,
            discovery_info.address,
            discovery_info.manufacturer_data,
        ):
            return self.async_abort(reason="not_supported")

        await self.async_set_unique_id(discovery_info.address.upper())
        self._abort_if_unique_id_configured()
        self.context["title_placeholders"] = {
            "name": discovery_info.name or "Ampaura Purea 3"
        }
        self._discovery_info = discovery_info
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Confirm adding a discovered appliance."""
        if user_input is not None:
            assert self._discovery_info is not None
            return self.async_create_entry(
                title=self._discovery_info.name or "Ampaura Purea 3",
                data={CONF_ADDRESS: self._discovery_info.address},
            )

        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={
                "name": self.context["title_placeholders"]["name"]
            },
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Allow adding a device by Bluetooth address."""
        errors: dict[str, str] = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip()
            if not _ADDRESS_PATTERN.fullmatch(address):
                errors[CONF_ADDRESS] = "invalid_address"
            else:
                await self.async_set_unique_id(address.upper())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Ampaura Purea 3 ({address[-5:]})",
                    data={CONF_ADDRESS: address},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS): str}),
            errors=errors,
        )

