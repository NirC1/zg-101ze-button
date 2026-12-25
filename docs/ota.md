# Signed Zigbee updates for ZG-101ZE

**Experimental.** This project targets the single-button TLSR8258F512ET32 with 512 KiB flash. A stock button or sb0.4a needs a one-time wired installation of a compatible receiver. Use sb0.5c or later for the receiver. Already provisioned? Follow the [wireless update instructions](../README.md#update-over-zigbee).

**Keep the included Tang programmer locked to sb0.4a.** All SB5 builds exceed its 128 KiB limit. The installation and recovery model in this repository runs in memory only. Do not feed SB5 images to that writer. Check the running version after a transfer. There is no automatic rollback.

| Image | Zigbee model | File version | Purpose |
| --- | --- | --- | --- |
| 1.1.3-sb0.4a | TS004F-SB0 | 0x11033015 | Working wired release |
| 1.1.3-sb0.5a | TS004F-SB5 | 0x11033016 | Historical bootstrap, watchdog too short |
| 1.1.3-sb0.5b | TS004F-SB5 | 0x11033017 | Historical test package, same watchdog problem |
| 1.1.3-sb0.5c | TS004F-SB5 | 0x11033018 | First receiver with the timing fix |
| 1.1.3-sb0.5d | TS004F-SB5 | 0x11033019 | Same fix, higher version to test the next update |

All SB5 revisions keep the same gestures. A tap toggles a bound light, a one-second hold sends Off, and the coordinator receives action and battery reports. Endpoint 1 retains the On/Off client and adds an OTA Upgrade client on cluster 0x0019. Only the exact SB5 fingerprint enables OTA in the [converter](../converter/scene_button_0.mjs).

## Why the receiver revision matters

On the 24 MHz board, verifying a valid manifest took about 3.3 seconds. The first two receivers reset after about one second, at byte 228, before the first erase. Sending a smaller block cannot change that computation. A fix in a new package only takes effect once it boots. An older receiver needs a controlled migration.

Starting with sb0.5c the [timer code](../firmware/ota/sb_board.c) keeps the watchdog enabled and allows about 12 seconds for this one check. It verifies the previous setting, changes just the high byte of the capture value and checks the readback. The [receiver](../firmware/ota/sb_ota.c) restores the normal interval on both acceptance and rejection. Any timer error blocks staging. The old images remain reproducible to support diagnosis.

The original board was migrated with a board-specific programmer and private backups. The public [bootstrap test](../firmware/ota/test_bootstrap.py) models staging in an empty slot B while sb0.4a runs in A. It performs no hardware I/O. An existing sb0.5a or sb0.5b installation needs a qualified wired migration or equivalent bench assistance before it can accept this fix.

## Run the rehearsal

Use Node 22.15 or later, Python 3.11+, a C compiler with AddressSanitizer and UndefinedBehaviorSanitizer, and the [Linux build dependencies](../README.md#build-and-check). Keep the private key on the signing computer. The following example creates a disposable key for testing. Images made with it must stay off real devices.

On the signing computer, create a new test directory outside the repository.

```sh
testdir=$(mktemp -d)
node firmware/ota/package.mjs keygen "$testdir/keys"
```

On the Linux builder, supply the absolute path to the public file only. If the machines are separate, copy just the public hex file to the builder. For an offline build add the [Monocypher 4.0.3 archive](https://monocypher.org/download/) to the existing archive directory. The [dependency script](../firmware/ota/dependency.sh) checks the SHA-512 digest before extracting it.

```sh
OTA_PUBLIC_KEY=/absolute/path/to/ota-public.hex bash firmware/build.sh
```

The build first reproduces the pinned sb0.4a image, then applies the [OTA changes](../firmware/ota/client.patch) in a disposable source tree. It checks the SB5 board profile, boot vectors, compiler dispatch tables, retention memory, slot size, public key and linked functions. The SDK's automatic downloader and flash reformatter remain excluded. Without the environment variable the build stops after sb0.4a.

For separate machines copy the resulting `firmware/artifacts/` directory back to the same path on the signing computer. Run from the repository root.

```sh
npm ci --prefix converter --ignore-scripts
node firmware/ota/package.mjs sign "$testdir/keys" firmware/artifacts/ota/sb0.5d.bin "$testdir/package"
bash firmware/ota/test.sh "$testdir/package"
```

The last command simulates sb0.5c receiving sb0.5d. It needs only the build artifacts and signed package. It never opens a serial port, contacts the bridge or publishes firmware. With `ARCHIVES` set and npm dependencies already installed, it can run without network access. Supplying an sb0.5b or sb0.5c package instead runs an older receiver in the simulator. Its simulated CPU has no real watchdog deadline.

## Upload over MQTT without copying files

This is the [Zigbee2MQTT inline upload](https://www.zigbee2mqtt.io/guide/usage/ota_updates.html#per-request-custom-index-firmware) used on the bench. Choose **one** delivery method. Start with a real sb0.5c receiver and the `pkg` directory produced by [signing and testing with its owner key](../README.md#2-sign-and-test-locally). Never use a disposable rehearsal package on hardware.

Replace `my_button` with the exact Zigbee2MQTT friendly name or IEEE address. This first command only prepares a private JSON file containing the entire signed image. Keep the file outside Git. The bridge stores a copy of the uploaded firmware under its data directory.

```sh
device='my_button'
node --input-type=module - "$pkg" "$device" <<'JS'
import {readFileSync, writeFileSync} from 'node:fs';
import {createHash, randomUUID} from 'node:crypto';
import assert from 'node:assert/strict';
const [dir, id] = process.argv.slice(2);
const [meta] = JSON.parse(readFileSync(dir + '/index.json', 'utf8'));
const data = readFileSync(dir + '/sb5-11033019.ota');
assert.equal(meta.fileVersion, 0x11033019);
assert.equal(createHash('sha512').update(data).digest('hex'), meta.sha512);
const request = {
  id, transaction: randomUUID(),
  default_maximum_data_size: 48,
  image_block_response_delay: 320,
  image_block_request_timeout: 150000,
  hex: {data: data.toString('hex'), file_name: 'sb5-' + randomUUID() + '.ota'}
};
writeFileSync(dir + '/sb5.ota-request.json', JSON.stringify(request), {flag:'wx', mode:0o600});
JS
```

Check the target and use an authenticated MQTT client configured for your broker. Publish the file as **one non-retained message** to the update topic. Adjust the base topic if needed. For example, with [Mosquitto](https://mosquitto.org/man/mosquitto_pub-1.html) configured for the correct broker, this command starts the update.

```sh
mosquitto_pub -t 'zigbee2mqtt/bridge/request/device/ota_update/update' -f "$pkg/sb5.ota-request.json"
```

Watch the [progress and reboot checks](../README.md#4-verify-the-running-version). This sends one request. It leaves the global index and update schedule unchanged.

## Prepare a later version

The version table is explicit. Add a new build name and a strictly higher 32-bit file version to [build.sh](../firmware/ota/build.sh). Keep the previous IDs unchanged. For example, the next available ID after sb0.5d is `0x1103301a`. Changing the filename alone has no effect.

Extend [test.sh](../firmware/ota/test.sh) with the installed and target versions. Include the starting image in the [bootstrap fixtures](../firmware/ota/test_bootstrap.py) and check the active slot in the [host test](../firmware/ota/test_client.c). Rebuild with the same public key, sign locally, run the new transfer case and use its generated filename and version in place of the sb0.5d example. Keep the original build and recovery records.

## Troubleshooting and recovery

| Symptom | What to check |
| --- | --- |
| No update entity | Verify the SB5 model, external converter, endpoint 1 `genOta` output and completed interview. The default catalog has no copy of your private package. |
| No response to a request | A sleeping client can miss a notification. Confirm the bridge is healthy and the previous attempt is idle. Try again near a normal wake. Startup also triggers a query. A physical tap may operate a bound light. |
| Download stops early | Verify the device build, owner key, manufacturer 4417, image type 47002 and higher file version. Check voltage under load. See the [watchdog issue](#why-the-receiver-revision-matters) for early builds. |
| Transfer interrupted | The next transfer starts at zero. Wait for a fresh running-version report before deciding whether to retry. Never interrupt power to an active update. |
| Stale version after reboot | Check the device announcement and interview in Zigbee2MQTT. While the device is awake, send `{"id":"my_button"}` to `zigbee2mqtt/bridge/request/device/ota_update/check`. Compare `update.installed_version` with the build. A negative availability response alone does not identify the installed version. |

After slot A has been reused, restoring its first sector alone cannot recover the old firmware. If boot fails or the enabled slot is ambiguous, stop. Recovery needs independent matching reads, a verified slot map and a programmer that preserves live network, identity and calibration sectors. Do not replay an old full-flash dump.

## How the update works

1. The client requests an image from coordinator endpoint 1 after joining and approximately every six hours on a normal wake. It also accepts matching Image Notify messages. A sleeping device may miss an immediate notification. [Zigbee2MQTT scheduling](https://www.zigbee2mqtt.io/guide/usage/ota_updates.html) lets the bridge wait for the next device query. The ordinary button is never used to approve or trigger an update.
2. The [receiver](../firmware/ota/sb_ota.c) accepts newer versions only, manufacturer 0x1141 and image type 47002. It asks for up to 48 bytes per block. It checks the coordinator, endpoint, transaction number, offset, lengths and version. Temporary 100 ms polling ends on completion, timeout, low power or loss of the network. An interrupted download starts again at offset zero.
3. A 56-byte Zigbee header precedes a manufacturer-specific subelement 0xf001 with a 64-byte SHA-512 digest and a 64-byte Ed25519 signature. The signature covers the first 126 bytes, including the image identity, total size and digest. Subelement 0 contains the padded Telink image and its CRC. The device uses [Monocypher](https://monocypher.org/manual/ed25519) to verify the signed manifest and checks the inner header before the first erase. The private signing key never belongs in firmware or on the bridge.
4. The [board adapter](../firmware/ota/sb_board.c) uses the [Telink dual-slot layout](https://doc.telink-semi.cn/doc/en/software/res/sdk/zigbee/zigbee_sdk_developer_manual_en/). Slots begin at 0x00000 and 0x40000, each capped at 0x34000 bytes. Only the inactive slot is erased. The receiver keeps its boot flag invalid while writing and checks power before each flash operation. The 2.8 V minimum is provisional pending measurements under radio and flash load.
5. The receiver verifies the CRC and signed digest against flash before sending Upgrade End and again before activation. It requires a matching coordinator response with an upgrade delay of at most 60 seconds. It enables the verified slot, disables the old boot flag, then requests a reset. A power loss between those two writes can leave both flags set. The client refuses further erases in that state.

The package includes a local `index.json` and an `.ota` file. The image path in the index is relative to the Zigbee2MQTT data directory. Keep these files private. This is a custom signed format for SB5. A normal stock button cannot use the package.

## What is proven and what remains

- On one 512 KiB ZG-101ZE with fixed 3.3 V power, a signed transfer from sb0.5a in B to sb0.5c in A required a temporary watchdog extension on the old receiver. After that the button received sb0.5d in B during a natural wake. No tap, external reset, timer intervention or wired flash programming was needed for this second update. A passive trace captured the longer interval for 3.3 seconds and the normal interval again before the next block.
- Zigbee2MQTT 2.14.4 delivered both 144,424-byte files via its [per-device upload](https://www.zigbee2mqtt.io/guide/usage/ota_updates.html#per-request-custom-index-firmware). The requests used 48-byte blocks, a 320 ms response delay and a 150,000 ms block request timeout. Each transfer took about 16½ minutes. One notification missed the sleeping receiver. Check for an actual download before retrying. Both new builds announced themselves, completed an interview, retained the On/Off binding and registered their OTA client.
- An independent readback matched all 144,228 payload bytes of sb0.5d in B. Slot A matched sb0.5c with just its enable byte cleared. Only B was bootable. The original identity and calibration sectors still matched. After a second restart, the button answered a fresh Zigbee update check with version 285421593.
- The [host tests](../firmware/ota/test_client.c) exercise the same C receiver against simulated flash in both directions. They inject low voltage, wrong identity, stale versions, packet and signature corruption, failed writes, replayed responses, clock wrap, interruption, a lost marker acknowledgement and readback damage.
- The [integration test](../converter/check_ota.mjs) sends real ZCL frames through the installed herdsman OTA session over pipes. It compares the reconstructed payload with the linked binary and checks the reboot in the flash model.
- The [wired migration model](../firmware/ota/test_bootstrap.py) uses synthetic non-application data. It stages a raw receiver in an empty slot B while preserving sb0.4a in A. Recovery of A's first sector is modelled only while the rest of A is still intact. The first OTA transfer can reuse A. A later recovery would need a separate, complete application restore that preserves live NV and factory data.
- The bench trial does not establish coin-cell endurance, sleep current, radio range, physical gesture delivery after the update or recovery after a power cut during activation. Before deploying another unit, back up the owner key securely and qualify a slot-aware wired recovery path on fresh matching reads. A key change currently requires wired reprovisioning.
