# ZG-101ZE button firmware

Custom firmware for the **single-button ZG-101ZE with a Telink TLSR8258F512ET32 and 512 KiB flash**. A tap toggles lights through the button’s On/Off bindings. A one-second hold switches them off. The button also reports actions and battery readings to the coordinator.

**Experimental OTA branch** · [Signed updates and verification](docs/ota.md). Start with sb0.5c or later for OTA. The existing sb0.4a needs a one-time wired upgrade. The included Tang writer remains limited to the original image.

The working source-only release is **1.1.3-sb0.4a**. It includes the application changes, a Zigbee2MQTT converter and experimental programming tools for the Tang Primer 20K Dock. The build needs separately obtained vendor components. See [licensing and dependencies](THIRD_PARTY.md).

| Input | Bound lights | Zigbee2MQTT |
| --- | --- | --- |
| Release before 1 second | Toggle once | `single` |
| Hold for 1 second | Off once | `hold` |
| Release after a hold | No further command | No further action |

Endpoint 1 uses the device’s binding table. There is no fixed destination or network key in the application. Reports to the coordinator and commands to bound lights are independent. Avoid a second Home Assistant automation that toggles the same light on `single`.

## Build and check

Use x86-64 Linux with GCC, GNU Make, Git, Bash, patch, tar, curl, bzip2 and Python 3.11 or later. Run in a disposable workspace without secrets. The script downloads the pinned upstream source and verifies the SDK and compiler archive hashes before extracting them. It runs the simulator, checks the linked image and verifies the final SHA-256.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install pytest==8.4.2
bash firmware/build.sh
```

For an offline build, set `UPSTREAM` to an absolute path to a checkout containing the [pinned commit](https://github.com/romasku/tuya-zigbee-switch/tree/c02f5ff50d1b274c2b63c74f7db275b329ae7213). Set `ARCHIVES` to an absolute directory containing `sdk.zip` and `compiler.tar.bz2` as specified in [build.sh](firmware/build.sh).

The output is `firmware/artifacts/scene_button_0.bin`, a 125,145-byte address-zero image. Its SHA-256 is `56de2103119568f9794772ab31741c30f58c1ae4a8cdd069a6f353324177ba99`. This version has no OTA receiver. A local build never opens the programmer.

## Wiring

**Check the exact board revision first.** Remove the coin cell and disconnect USB before wiring. Use a single 3.3 V supply. Disconnect all programmer leads before reinstalling the battery.

### Button pinout

Face the component side toward you with the switch above the chip and the five holes on the right. The dot marks chip pin 1. Count five contacts from the left along the bottom edge. **Chip pin 5 (PA7/SWS) connects to board hole 3.** The blue line shows connectivity. The parts are enlarged for clarity.

![ZG-101ZE with the switch above the chip. Board holes from top to bottom are 3V3, GND, SWS, PB1 and PB7.](docs/pinout.svg)

### Tang Primer 20K Dock

View the Dock from the front, with the red switches on the right and the USB ports at the bottom. Count columns from the left on the rightmost J14 socket. On the button, count from the square positive pad. The drawing shows the fixed-supply setup for the service design.

![J14 wiring. 3V3 to hole 1, ground to 2, P8 directly and T8 through 1 kΩ to 3. R8 senses 3V3 through 1 kΩ with 10 kΩ to ground. Holes 4 and 5 stay open.](docs/wiring.svg)

Hole 4 is PB1. The ADC drives it high during supply measurements. Leave it unloaded. Hole 5 is PB7 and can stay open for scheduled wake. The signal junction on hole 3 and the R8 divider are separate circuits.

Read the [Tang bench guide](tang/README.md) before connecting a target. It covers pin checks, a private double backup, offline rehearsal and the limits of recovery. A failed flash can leave the button unable to boot. Never share a flash dump, capture or recovery directory.

## Zigbee2MQTT and Home Assistant

1. Review [scene_button_0.mjs](converter/scene_button_0.mjs) before installing it. An [external converter](https://www.zigbee2mqtt.io/advanced/more/external_converters.html) runs JavaScript on the bridge. Check your bridge’s external JS setting.
2. After flashing, wake the button and request a fresh [device interview](https://www.zigbee2mqtt.io/guide/usage/mqtt_topics_and_messages.html#zigbee2mqtt-bridge-request-device-interview) if it retains the stock identity. Cold boot opens a 12-second service window. An automatic interview may finish first. Wait for it to complete before requesting a manual one.
3. Look for model `TS004F-SB0`, manufacturer `ja5osu5g`, build `1.1.3-sb0.4a` and an external definition. Verify the endpoint 1 [On/Off binding](https://www.zigbee2mqtt.io/guide/usage/binding.html) to the intended light. The firmware creates no binding automatically.
4. Check for `single`, `hold`, `battery` (%) and `voltage` (mV). Home Assistant can use the MQTT device triggers. Voltage on the bench reflects the supply. Coin-cell percentage is an approximate linear estimate and can fluctuate under load.

Run the converter tests with Node 22 and npm.

```sh
cd converter
npm ci --ignore-scripts
npm test
```

## Test coverage and limits

One board passed full readback, sustained startup, two scheduled no-tap reboots, a manual interview and battery-powered gesture tests. A bound relay toggled and switched off during the close-range test. At another position some actions reached the coordinator without the expected relay transition. The cause is unresolved. Verify the installation where the button will be used.

Rejoin with backoff is implemented. Recovery after a forced parent outage, the optional PB7 wake, battery life and interrupted flash recovery remain unverified on hardware. See [validation notes](docs/validation.md).

## License

[MIT](LICENSE) covers the original contributions. Upstream code retains its [own terms](THIRD_PARTY.md). This independent project makes no certification or endorsement claim.
