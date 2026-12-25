"""Focused tests for MQTT subscription and telemetry handling."""

import asyncio
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

_COMPONENT = Path(__file__).parents[1] / "custom_components" / "ampaura_purea3"
_PACKAGE = "ampaura_mqtt_test"


def _load_module(name: str):
    spec = importlib.util.spec_from_file_location(
        f"{_PACKAGE}.{name}", _COMPONENT / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _nova(records: bytes) -> bytes:
    body = bytes.fromhex("00 80 01 00 00 00 00 00") + records
    frame = bytearray(bytes.fromhex("4e 4f 56 41 00 01 02 00"))
    frame.extend(bytes.fromhex("00 00 40 00 00 00 00 00"))
    frame.extend((len(body) + 2).to_bytes(2, "little"))
    frame.extend(bytes.fromhex("00 00 00 00 01 00"))
    frame.extend(body)
    return bytes(frame)


def _message(payload: bytes, *, retain: bool = False):
    return types.SimpleNamespace(payload=payload, retain=retain)


def _output(value: int) -> bytes:
    return _nova(bytes.fromhex("0a 00 ff 00 00 00 01 00") + bytes([value]))


def _ack(command: bytes) -> bytes:
    response = bytearray(command[:-1])
    response[6] = 2
    response[10] = 0x10
    response[16:18] = (len(response) - 22).to_bytes(2, "little")
    response[25] = 0xFF
    response[38:40] = b"\x00\x00"
    return bytes(response)


class _Coordinator:
    def __init__(self, hass, **kwargs):
        self.hass = hass
        self.last_update_success = True
        self.updates = 0

    @classmethod
    def __class_getitem__(cls, _item):
        return cls

    def async_set_updated_data(self, data):
        self.data = data
        self.updates += 1

    def async_update_listeners(self):
        self.updates += 1


class _CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator

    @classmethod
    def __class_getitem__(cls, _item):
        return cls

    @property
    def available(self):
        return True


class MqttCoordinatorTests(unittest.IsolatedAsyncioTestCase):
    """Verify binary subscriptions, state updates, and cleanup."""

    def setUp(self):
        self.modules = patch.dict(sys.modules, {})
        self.modules.start()
        self.addCleanup(self.modules.stop)

        package = types.ModuleType(_PACKAGE)
        package.__path__ = [str(_COMPONENT)]
        sys.modules[_PACKAGE] = package
        for name in (
            "homeassistant",
            "homeassistant.components",
            "homeassistant.components.mqtt",
            "homeassistant.components.sensor",
            "homeassistant.components.switch",
            "homeassistant.config_entries",
            "homeassistant.const",
            "homeassistant.core",
            "homeassistant.exceptions",
            "homeassistant.helpers",
            "homeassistant.helpers.event",
            "homeassistant.helpers.device_registry",
            "homeassistant.helpers.entity_platform",
            "homeassistant.helpers.update_coordinator",
        ):
            sys.modules[name] = types.ModuleType(name)

        mqtt = sys.modules["homeassistant.components.mqtt"]
        mqtt.async_subscribe = AsyncMock()
        mqtt.async_subscribe_connection_status = Mock()
        mqtt.is_connected = Mock(return_value=True)
        mqtt.async_wait_for_mqtt_client = AsyncMock(return_value=True)
        mqtt.async_publish = AsyncMock()
        sys.modules["homeassistant.components"].mqtt = mqtt
        sys.modules["homeassistant.config_entries"].ConfigEntry = object
        sys.modules["homeassistant.const"].Platform = types.SimpleNamespace(
            SENSOR="sensor", SWITCH="switch"
        )
        sys.modules["homeassistant.const"].PERCENTAGE = "%"
        sys.modules["homeassistant.const"].UnitOfPower = types.SimpleNamespace(WATT="W")
        sys.modules["homeassistant.core"].HomeAssistant = object
        sys.modules["homeassistant.core"].callback = lambda fn: fn
        sys.modules["homeassistant.exceptions"].ConfigEntryError = type(
            "ConfigEntryError", (Exception,), {}
        )
        sys.modules["homeassistant.exceptions"].ConfigEntryNotReady = type(
            "ConfigEntryNotReady", (Exception,), {}
        )
        sys.modules["homeassistant.exceptions"].HomeAssistantError = type(
            "HomeAssistantError", (Exception,), {}
        )
        self.call_later = Mock(side_effect=lambda *args: Mock())
        sys.modules["homeassistant.helpers.event"].async_call_later = self.call_later
        sys.modules[
            "homeassistant.helpers.update_coordinator"
        ].DataUpdateCoordinator = _Coordinator
        sys.modules[
            "homeassistant.helpers.update_coordinator"
        ].CoordinatorEntity = _CoordinatorEntity
        sys.modules["homeassistant.components.switch"].SwitchEntity = type(
            "SwitchEntity", (), {}
        )
        sensor = sys.modules["homeassistant.components.sensor"]
        sensor.SensorEntity = type("SensorEntity", (), {})
        sensor.SensorDeviceClass = types.SimpleNamespace(BATTERY="battery", POWER="power")
        sensor.SensorStateClass = types.SimpleNamespace(MEASUREMENT="measurement")
        sys.modules["homeassistant.helpers.device_registry"].DeviceInfo = dict
        sys.modules["homeassistant.helpers.entity_platform"].AddEntitiesCallback = object
        _load_module("const")
        _load_module("protocol")
        self.module = _load_module("coordinator")
        self.integration = _load_module("__init__")
        self.mqtt = mqtt
        self.entry = types.SimpleNamespace(
            data={"topic_group": "49152", "device_id": "device123"},
            title="Station",
        )
        self.hass = object()

    async def test_binary_subscription_updates_and_cleans_up(self):
        unsubscribe = Mock()
        unsubscribe_status = Mock()
        self.mqtt.async_subscribe.return_value = unsubscribe
        self.mqtt.async_subscribe_connection_status.return_value = unsubscribe_status
        coordinator = self.module.AmpauraCoordinator(self.hass, self.entry)

        await coordinator.async_start()

        self.mqtt.async_subscribe.assert_awaited_once_with(
            self.hass,
            "EMS/49152/device123",
            coordinator._handle_message,
            qos=1,
            encoding=None,
        )
        payload = _nova(
            bytes.fromhex("05 00 ff 00 00 00 16 00 76 02") + bytes(20)
            + bytes.fromhex("0f 00 ff 00 00 00 01 00 64")
            + bytes.fromhex("04 00 ff 00 00 00 0f 00")
            + b"AMP24902000087\x00"
        )
        coordinator._handle_message(_message(payload))
        self.assertEqual(coordinator.data.battery_percentage, 63.0)
        self.assertEqual(coordinator.data.serial, "AMP24902000087")
        self.assertEqual(coordinator.data.notification_length, len(payload))

        coordinator._handle_message(
            _message(_nova(bytes.fromhex("0a 00 ff 80 00 00 00 00")))
        )
        self.assertEqual(coordinator.data.battery_percentage, 63.0)
        self.assertEqual(coordinator.data.serial, "AMP24902000087")

        coordinator._connection_changed(False)
        self.assertFalse(coordinator.connected)
        coordinator._connection_changed(True)
        self.assertTrue(coordinator.connected)
        coordinator.async_shutdown()
        unsubscribe.assert_called_once_with()
        unsubscribe_status.assert_called_once_with()

    async def test_invalid_payloads_do_not_overwrite_state(self):
        coordinator = self.module.AmpauraCoordinator(self.hass, self.entry)
        coordinator._handle_message(
            _message(
                _nova(bytes.fromhex("05 00 ff 00 00 00 16 00 9e 02") + bytes(20))
            )
        )
        with self.assertLogs(self.module.__name__, level="WARNING"):
            coordinator._handle_message(_message(b"bad"))
            coordinator._handle_message(_message("not bytes"))
        self.assertEqual(coordinator.data.battery_percentage, 67)
        self.assertEqual(coordinator.updates, 1)

    async def test_solar_power_updates_and_preserves_zero(self):
        coordinator = self.module.AmpauraCoordinator(self.hass, self.entry)

        def solar_record(watts):
            return (
                bytes.fromhex("23 00 ff 00 00 00 36 00")
                + bytes(7)
                + watts.to_bytes(2, "little")
                + bytes(45)
            )

        coordinator._handle_message(_message(_nova(solar_record(511))))
        self.assertEqual(coordinator.data.solar_power, 511)
        coordinator._handle_message(
            _message(_nova(bytes.fromhex("0e 00 ff 00 00 00 01 00 00")))
        )
        self.assertEqual(coordinator.data.solar_power, 511)
        coordinator._handle_message(_message(_nova(solar_record(0))))
        self.assertEqual(coordinator.data.solar_power, 0)

    async def test_solar_sensor_exposes_reported_watts(self):
        sensor = _load_module("sensor")
        coordinator = self.module.AmpauraCoordinator(self.hass, self.entry)
        coordinator.data = self.module.ApplianceData(solar_power=508)
        self.entry.entry_id = "entry-1"
        hass = types.SimpleNamespace(data={"ampaura_purea3": {"entry-1": coordinator}})
        add_entities = Mock()
        await sensor.async_setup_entry(hass, self.entry, add_entities)
        solar = add_entities.call_args.args[0][2]
        self.assertEqual(solar.native_value, 508)
        self.assertEqual(solar._attr_device_class, "power")
        self.assertEqual(solar._attr_native_unit_of_measurement, "W")
        self.assertEqual(solar._attr_state_class, "measurement")

    async def test_switch_commands_preserve_bits_and_serialize(self):
        coordinator = self.module.AmpauraCoordinator(self.hass, self.entry)
        coordinator.connected = True
        coordinator._handle_message(_message(_output(0x0E)))
        first_published = asyncio.Event()
        second_published = asyncio.Event()

        async def publish(_hass, topic, _payload, **kwargs):
            self.assertEqual(topic, "EMS-PUB/49152/device123")
            self.assertEqual(kwargs, {"qos": 1, "retain": False})
            if self.mqtt.async_publish.await_count == 1:
                first_published.set()
            else:
                second_published.set()

        self.mqtt.async_publish.side_effect = publish
        first = asyncio.create_task(coordinator.async_set_output(0x01, True))
        await first_published.wait()
        second = asyncio.create_task(coordinator.async_set_output(0x70, True))
        await asyncio.sleep(0)
        self.assertEqual(self.mqtt.async_publish.await_count, 1)
        payload = self.mqtt.async_publish.await_args.args[2]
        coordinator._handle_message(_message(_ack(payload)))
        coordinator._handle_message(_message(_output(payload[-1])))
        await first
        await second_published.wait()
        payload = self.mqtt.async_publish.await_args.args[2]
        coordinator._handle_message(_message(_ack(payload)))
        coordinator._handle_message(_message(_output(payload[-1])))
        await second
        payloads = [call.args[2] for call in self.mqtt.async_publish.await_args_list]
        self.assertEqual([payload[-1] for payload in payloads], [0x0F, 0x7F])
        self.assertEqual(coordinator.data.output_state, 0x7F)

    async def test_retained_or_stale_state_cannot_control(self):
        coordinator = self.module.AmpauraCoordinator(self.hass, self.entry)
        coordinator.connected = True
        coordinator._handle_message(_message(_output(0), retain=True))
        error = sys.modules["homeassistant.exceptions"].HomeAssistantError
        with self.assertRaisesRegex(error, "Recent output telemetry"):
            await coordinator.async_set_output(1, True)
        coordinator._handle_message(_message(_output(0)))
        coordinator._output_expired(None)
        with self.assertRaisesRegex(error, "Recent output telemetry"):
            await coordinator.async_set_output(1, True)
        self.mqtt.async_publish.assert_not_awaited()

    async def test_timeout_invalidates_state_even_after_early_telemetry(self):
        coordinator = self.module.AmpauraCoordinator(self.hass, self.entry)
        coordinator.connected = True
        coordinator._handle_message(_message(_output(0)))

        async def publish(_hass, _topic, payload, **_kwargs):
            coordinator._handle_message(_message(_output(1)))
            coordinator._handle_message(_message(_ack(payload)))

        self.mqtt.async_publish.side_effect = publish
        error = sys.modules["homeassistant.exceptions"].HomeAssistantError
        with patch.object(self.module, "_COMMAND_TIMEOUT", 0.01):
            with self.assertRaisesRegex(error, "not acknowledged and confirmed"):
                await coordinator.async_set_output(1, True)
        self.assertFalse(coordinator.output_state_fresh)

    async def test_disconnect_invalidates_output_state(self):
        coordinator = self.module.AmpauraCoordinator(self.hass, self.entry)
        coordinator.connected = True
        coordinator._handle_message(_message(_output(1)))
        coordinator._connection_changed(False)
        coordinator._connection_changed(True)
        self.assertFalse(coordinator.output_state_fresh)

    async def test_unrelated_acknowledgment_is_not_accepted(self):
        coordinator = self.module.AmpauraCoordinator(self.hass, self.entry)
        coordinator.connected = True
        coordinator._handle_message(_message(_output(0)))

        async def publish(_hass, _topic, payload, **_kwargs):
            response = bytearray(_ack(payload))
            response[22] ^= 1
            coordinator._handle_message(_message(bytes(response)))
            coordinator._handle_message(_message(_output(1)))

        self.mqtt.async_publish.side_effect = publish
        error = sys.modules["homeassistant.exceptions"].HomeAssistantError
        with patch.object(self.module, "_COMMAND_TIMEOUT", 0.01):
            with self.assertRaisesRegex(error, "not acknowledged and confirmed"):
                await coordinator.async_set_output(1, True)
        self.assertFalse(coordinator.output_state_fresh)

    async def test_switch_entities_report_state_and_forward_controls(self):
        switch = _load_module("switch")
        coordinator = self.module.AmpauraCoordinator(self.hass, self.entry)
        coordinator.connected = True
        coordinator._handle_message(_message(_output(0x71)))
        coordinator.async_set_output = AsyncMock()
        self.entry.entry_id = "entry-1"
        hass = types.SimpleNamespace(data={"ampaura_purea3": {"entry-1": coordinator}})
        add_entities = Mock()
        await switch.async_setup_entry(hass, self.entry, add_entities)
        ac, dc, usb = add_entities.call_args.args[0]
        self.assertEqual([ac.is_on, dc.is_on, usb.is_on], [True, False, True])
        self.assertTrue(ac.available)
        await dc.async_turn_on()
        coordinator.async_set_output.assert_awaited_once_with(0x0E, True)
        coordinator._output_expired(None)
        self.assertFalse(ac.available)

    async def test_failed_subscribe_removes_connection_listener(self):
        unsubscribe_status = Mock()
        self.mqtt.async_subscribe_connection_status.return_value = unsubscribe_status
        self.mqtt.async_subscribe.side_effect = RuntimeError("subscription failed")
        coordinator = self.module.AmpauraCoordinator(self.hass, self.entry)

        with self.assertRaisesRegex(RuntimeError, "subscription failed"):
            await coordinator.async_start()
        unsubscribe_status.assert_called_once_with()

    async def test_entry_setup_and_unload(self):
        unsubscribe = Mock()
        unsubscribe_status = Mock()
        self.mqtt.async_subscribe.return_value = unsubscribe
        self.mqtt.async_subscribe_connection_status.return_value = unsubscribe_status
        hass = types.SimpleNamespace(
            data={},
            config_entries=types.SimpleNamespace(
                async_forward_entry_setups=AsyncMock(),
                async_unload_platforms=AsyncMock(return_value=True),
            ),
        )
        self.entry.entry_id = "entry-1"

        self.assertTrue(await self.integration.async_setup_entry(hass, self.entry))
        self.assertIn("entry-1", hass.data["ampaura_purea3"])
        self.assertTrue(await self.integration.async_unload_entry(hass, self.entry))
        self.assertNotIn("ampaura_purea3", hass.data)
        unsubscribe.assert_called_once_with()
        unsubscribe_status.assert_called_once_with()

    async def test_legacy_entry_is_rejected_with_reconfiguration_message(self):
        self.entry.data = {"address": "00:11:22:33:44:55"}
        with self.assertRaisesRegex(
            sys.modules["homeassistant.exceptions"].ConfigEntryError,
            "removed and re-added",
        ):
            await self.integration.async_setup_entry(self.hass, self.entry)

    async def test_setup_failure_unsubscribes_and_removes_entry(self):
        unsubscribe = Mock()
        unsubscribe_status = Mock()
        self.mqtt.async_subscribe.return_value = unsubscribe
        self.mqtt.async_subscribe_connection_status.return_value = unsubscribe_status
        hass = types.SimpleNamespace(
            data={},
            config_entries=types.SimpleNamespace(
                async_forward_entry_setups=AsyncMock(
                    side_effect=RuntimeError("platform error")
                )
            ),
        )
        self.entry.entry_id = "entry-1"

        with self.assertRaisesRegex(RuntimeError, "platform error"):
            await self.integration.async_setup_entry(hass, self.entry)
        self.assertNotIn("ampaura_purea3", hass.data)
        unsubscribe.assert_called_once_with()
        unsubscribe_status.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
