# Ampaura Purea 3 for Home Assistant

The Ampaura Purea 3 is a portable LiFePO4 power station. This custom
integration discovers it over Bluetooth Low Energy and adds a serial-number
sensor and a battery-level sensor. Setup can use Bluetooth discovery or a
device's Bluetooth address.

The implementation is based on the supplied Wireshark capture. It subscribes
to the observed writable/notifiable GATT characteristic, sends the captured
read-only `NOVA` information request, and extracts the station serial from the
reply. The battery-level sensor decodes the one-byte state-of-charge record
(`0x0f`) from periodic notifications. Other electrical telemetry and control
commands are not exposed yet because their field meanings or safe command
encoding are not sufficiently established. Notification payloads are not
stored as entity attributes because they include local network details.

Install `custom_components/ampaura_purea3` under Home Assistant's
`custom_components` directory, restart Home Assistant, then add **Ampaura
Purea 3** from the Integrations page.
