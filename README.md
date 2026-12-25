# ZG-101ZE button firmware

Custom firmware for the **single-button ZG-101ZE with a Telink TLSR8258F512ET32 and 512 KiB flash**. A tap toggles lights through the button’s On/Off bindings. A one-second hold switches them off. The button also reports actions and battery readings to the coordinator.

**Signed Zigbee OTA works on the tested board.** It received **sb0.5d** from **sb0.5c** on a normal wake, rebooted and rejoined without a tap or wired programming. The active image matched the signed payload byte for byte. Testing used a fixed 3.3 V supply. See [how to update](#update-over-zigbee) and the [bench results](docs/ota.md#what-is-proven-and-what-remains).

This is a source-only project. You build the firmware and sign updates with your own key. The repository includes a [Zigbee2MQTT converter](converter/scene_button_0.mjs) and experimental tools for a Tang Primer 20K Dock. The build downloads [third-party dependencies](THIRD_PARTY.md) separately.

| Input | Bound lights | Zigbee2MQTT |
| --- | --- | --- |
| Release before 1 second | Toggle once | `single` |
| Hold for 1 second | Off once | `hold` |
| Release after a hold | No further command | No further action |

Endpoint 1 uses the device’s binding table. There is no fixed destination or network key in the application. Reports to the coordinator and commands to bound lights are independent. Avoid a second Home Assistant automation that toggles the same light on `single`.

## Which version do I have?

Check the model and software build in Zigbee2MQTT before choosing a path.

| Running firmware | Next step |
| --- | --- |
| Stock `TS004F` or `TS004F-SB0` / sb0.4a | A compatible SB5 receiver needs a **one-time wired installation**. The public [Tang bench](tang/README.md) can install sb0.4a only. You can [rehearse OTA offline](docs/ota.md#run-the-rehearsal). |
| `TS004F-SB5` / sb0.5a or sb0.5b | The watchdog can reset the chip during signature verification. See [migration limits](docs/ota.md#why-the-receiver-revision-matters) before trying an update. |
| `TS004F-SB5` / sb0.5c | Follow the [wireless update](#update-over-zigbee) below using the key that provisioned the receiver. |
| `TS004F-SB5` / sb0.5d | Already on the latest tested build. A [future update](docs/ota.md#prepare-a-later-version) needs a higher file version and the same signing key. |

> [!WARNING]
> The supplied writer replaces 128 KiB. SB5 images are larger. **Do not pass an SB5 image to the sb0.4a writer.** This repository has no live SB5 installer or automatic rollback. A converter alone cannot add OTA to stock firmware.

## Build and check

Use x86-64 Linux with GCC, GNU Make, Git, Bash, patch, tar, curl, bzip2 and Python 3.11 or later. Run in a disposable workspace without secrets. The script downloads the pinned upstream source and verifies the SDK and compiler archive hashes before extracting them. It runs the simulator, checks the linked image and verifies the final SHA-256.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install pytest==8.4.2
```

For **sb0.4a only**, run `bash firmware/build.sh` with `OTA_PUBLIC_KEY` unset. The output is `firmware/artifacts/scene_button_0.bin`, a 125,145-byte address-zero image with SHA-256 `56de2103119568f9794772ab31741c30f58c1ae4a8cdd069a6f353324177ba99`. It has no OTA receiver.

For **SB5**, use the command below. An offline build needs `UPSTREAM` pointing to a checkout containing the [pinned commit](https://github.com/romasku/tuya-zigbee-switch/tree/c02f5ff50d1b274c2b63c74f7db275b329ae7213) and `ARCHIVES` pointing to a directory containing `sdk.zip`, `compiler.tar.bz2` and `monocypher-4.0.3.tar.gz`. Use absolute paths. Building never opens a programmer.

## Update over Zigbee

This example updates **sb0.5c → sb0.5d** with Zigbee2MQTT 2.14.4. Run commands from the repository root. If you do not already have a provisioned receiver, start with the [offline rehearsal](docs/ota.md#run-the-rehearsal), which includes key generation.

### 1. Build with the receiver’s public key

On the [Linux builder](#build-and-check), provide just the existing `ota-public.hex`. Keep the matching `ota-private.pem` on the signing computer, outside the checkout. Back it up securely. A newly generated key cannot update an existing receiver.

```sh
OTA_PUBLIC_KEY=/absolute/path/to/ota-public.hex bash firmware/build.sh
```

If you use separate computers, copy the entire `firmware/artifacts/` directory back to that path in the same source revision on the signing computer.

### 2. Sign and test locally

Use Node.js 22.15 or later, npm, Python 3.11+ and a C compiler with AddressSanitizer and UndefinedBehaviorSanitizer. Set `keys` to the directory containing your original key pair. The signing tool creates a new output directory and refuses to overwrite an existing one.

```sh
keys="$HOME/zg-101ze-keys"
pkg="$(mktemp -d)/sb0.5d"
npm ci --prefix converter --ignore-scripts
node firmware/ota/package.mjs sign "$keys" firmware/artifacts/ota/sb0.5d.bin "$pkg"
bash firmware/ota/test.sh "$pkg"
```

Wait for the simulated reboot and a passing herdsman OTA session. The package contains `index.json` and **`sb5-11033019.ota`**. Only the signed `.ota` file goes to the bridge. Keep raw `.bin` files, signing keys and flash backups private.

### 3. Send one update

1. [Install the converter](#zigbee2mqtt-and-home-assistant). Confirm the intended device shows `TS004F-SB5`, build `1.1.3-sb0.5c` and endpoint 1 output `genOta`. Check stable power and a good link. The receiver refuses writes below 2.8 V. A coin-cell transfer has yet to be validated.
2. Copy `$pkg/sb5-11033019.ota` to `ota/sb5-11033019.ota` under the **Zigbee2MQTT data directory**. Create the `ota` directory if needed. If you have MQTT access only, use the [inline upload](docs/ota.md#upload-over-mqtt-without-copying-files) instead.
3. Replace `my_button` with the device’s friendly name or IEEE address. Publish the following JSON **once, without retain**, to `zigbee2mqtt/bridge/request/device/ota_update/update`. Adjust the base topic if yours differs. The [per-request settings](https://www.zigbee2mqtt.io/guide/usage/ota_updates.html#per-request-custom-index-firmware) apply to this transfer only.

```json
{
  "id": "my_button",
  "url": "ota/sb5-11033019.ota",
  "default_maximum_data_size": 48,
  "image_block_response_delay": 320,
  "image_block_request_timeout": 150000
}
```

### 4. Verify the running version

Watch `zigbee2mqtt/my_button` for `update.progress` and `zigbee2mqtt/bridge/response/device/ota_update/update` for the result. A sleeping button can miss a notification. If the request times out, confirm the device is idle before retrying near a wake. Leave power connected throughout the download and reboot. Each bench transfer took about 16½ minutes.

After the device announces itself and the interview finishes, verify **`1.1.3-sb0.5d`**, installed file version **`285421593`** (`0x11033019`), an idle updater and the original binding. A progress reading of 100% alone does not confirm activation. See [troubleshooting and recovery](docs/ota.md#troubleshooting-and-recovery).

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

1. Review [scene_button_0.mjs](converter/scene_button_0.mjs). It runs JavaScript on the bridge. Check `advanced.enable_external_js`, then save the file under **Settings → Dev console → External converters** in Zigbee2MQTT. See the [converter guide](https://www.zigbee2mqtt.io/advanced/more/external_converters.html) for file installation.
2. After flashing, let the automatic interview finish. If the old identity persists, request a fresh [device interview](https://www.zigbee2mqtt.io/guide/usage/mqtt_topics_and_messages.html#zigbee2mqtt-bridge-request-device-interview) while the button is awake. Cold boot opens a 12-second service window.
3. Check manufacturer `ja5osu5g` and an external definition. The converter enables OTA for `TS004F-SB5` only. It also supports `TS004F-SB0` on sb0.4a. Verify the endpoint 1 [On/Off binding](https://www.zigbee2mqtt.io/guide/usage/binding.html) to the intended light. The firmware creates no binding automatically.
4. Check for `single`, `hold`, `battery` (%) and `voltage` (mV). Home Assistant can use the MQTT device triggers. Voltage on the bench reflects the supply. Coin-cell percentage is an approximate linear estimate and can fluctuate under load.

Run the converter tests with Node 22 and npm.

```sh
cd converter
npm ci --ignore-scripts
npm test
```

## Test coverage and limits

On **sb0.4a**, one board passed full readback, sustained startup, two scheduled no-tap reboots, a manual interview and battery-powered gesture tests. A bound relay toggled and switched off during the close-range test. At another position some actions reached the coordinator without the expected relay transition. The cause is unresolved. Verify the installation where the button will be used.

On **SB5**, the [two signed transfers](docs/ota.md#what-is-proven-and-what-remains) used fixed power. Battery-powered gesture delivery after OTA, recovery after a forced parent outage, optional PB7 wake, battery life and interrupted flash recovery remain unverified on hardware. See [sb0.4a validation notes](docs/validation.md).

## License

[MIT](LICENSE) covers the original contributions. Upstream code retains its [own terms](THIRD_PARTY.md). This independent project makes no certification or endorsement claim.
