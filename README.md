# Ampaura Purea 3 for Home Assistant

This custom integration subscribes to an Ampaura Purea 3's MQTT telemetry and
provides serial-number, battery-level, and solar input power sensors and AC,
DC, and USB output switches. It uses Home Assistant's
configured MQTT integration; it does not run a broker.

## Setup

1. In **Settings > Marketplace**, select **Add from link**, enter
   `https://github.com/dbayub/HAAmpuraPurea3`, and install the integration.
   Alternatively, copy `custom_components/ampaura_purea3` into Home
   Assistant's `custom_components` directory and restart Home Assistant.
2. Configure Home Assistant's MQTT integration to connect to your local broker.
3. Configure your network and broker so the station connects to that broker.
   The observed station resolves `emsau-mqtt.ampauraconnect.com` and uses
   MQTT 3.1 on port 1883. A local DNS override may redirect it, provided the
   station uses that DNS server and the broker accepts its connection and
   publishes. Broker authentication and network routing are separate setup
   tasks. The captured connection is unencrypted, so restrict the broker to
   trusted networks and do not expose it to the internet.
4. Add **Ampaura Purea 3** in Home Assistant and enter the topic group and MQTT
   device ID from `EMS/<group>/<device ID>`. These are not the Bluetooth
   address or necessarily the printed serial number.

Existing Bluetooth-based entries must be removed and re-added with the MQTT
topic identifiers. Existing BLE entities will not be automatically migrated.

The station must publish telemetry before the sensors obtain values; the
integration does not request telemetry or start the station. Sensor availability
reflects the broker connection, not proof the station is online.
Battery charge is decoded from the reported value in tenths of a percent;
this mapping matches the labeled charging capture.
Solar input power is reported in watts based on the same capture.

Output switches require output telemetry received within the last 60 seconds.
Commands preserve the most recently reported states of the other outputs and
wait up to 40 seconds for an acknowledgment and subsequent matching telemetry.
A failed or timed-out command requires fresh telemetry before another attempt.
Avoid controlling outputs from another client at the same time: its changes
could occur between the latest telemetry and a command. **Output control is
experimental and failed in the captured Home Assistant tests**: the station
received the MQTT messages but did not acknowledge the commands or change its
reported output state. Those tests used MQTT QoS 1; commands now use QoS 2,
matching successful app traffic. This change has not yet been tested on the
station, and other command differences may remain. The app capture includes
acknowledgments but no subsequent periodic output telemetry, so a command may
still time out even if the station acts on it.

Lighting commands, charging controls, and historical statistics are not exposed
because their framing and field meanings have not been verified. Raw payloads
are not stored as entity attributes because they can include network details.
