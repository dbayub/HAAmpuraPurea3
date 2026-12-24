"""Config flow for Ampaura Purea 3 MQTT telemetry."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow

from .const import CONF_DEVICE_ID, CONF_TOPIC_GROUP, DEFAULT_TOPIC_GROUP, DOMAIN
from .protocol import valid_topic_component


class AmpauraConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configure the MQTT topic identifying a power station."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Create an entry for a station's MQTT topic."""
        errors: dict[str, str] = {}
        if user_input is not None:
            group = user_input[CONF_TOPIC_GROUP].strip()
            device_id = user_input[CONF_DEVICE_ID].strip()
            if not valid_topic_component(group):
                errors[CONF_TOPIC_GROUP] = "invalid_topic_component"
            if not valid_topic_component(device_id):
                errors[CONF_DEVICE_ID] = "invalid_topic_component"
            if not errors:
                await self.async_set_unique_id(f"{group}/{device_id}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Ampaura Purea 3 ({device_id})",
                    data={CONF_TOPIC_GROUP: group, CONF_DEVICE_ID: device_id},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_TOPIC_GROUP, default=DEFAULT_TOPIC_GROUP
                    ): str,
                    vol.Required(CONF_DEVICE_ID): str,
                }
            ),
            errors=errors,
        )
