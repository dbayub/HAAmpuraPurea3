"""Constants for the Ampaura Purea 3 integration."""

from homeassistant.const import Platform

DOMAIN = "ampaura_purea3"
CONF_TOPIC_GROUP = "topic_group"
CONF_DEVICE_ID = "device_id"
DEFAULT_TOPIC_GROUP = "49152"
PLATFORMS = [Platform.SENSOR, Platform.SWITCH]
