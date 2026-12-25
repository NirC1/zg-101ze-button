# Signed Zigbee updates for ZG-101ZE

**Experimental, tested offline.** This branch targets the single-button TLSR8258F512ET32 with 512 KiB flash. The deployed sb0.4a cannot receive an update. It needs a one-time wired installation of an OTA-capable build.

**Keep the Tang programmer locked to sb0.4a.** The two experimental images exceed its 128 KiB limit. The new installation and recovery model runs in memory only. Do not feed these images to the existing writer. A successful transfer does not prove that the new image will boot, and there is no automatic rollback.

| Image | Zigbee model | File version | Purpose |
| --- | --- | --- | --- |
| 1.1.3-sb0.4a | TS004F-SB0 | 0x11033015 | Working wired release |
| 1.1.3-sb0.5a | TS004F-SB5 | 0x11033016 | First installation candidate |
| 1.1.3-sb0.5b | TS004F-SB5 | 0x11033017 | Signed upgrade for the rehearsal |

Both SB5 builds use the same application with distinct versions. A tap toggles a bound light, a one-second hold sends Off, and the coordinator receives action and battery reports. Endpoint 1 retains the On/Off client and adds an OTA Upgrade client on cluster 0x0019. Only the exact SB5 fingerprint enables OTA in the [converter](../converter/scene_button_0.mjs).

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
npm ci --prefix converter
node firmware/ota/package.mjs sign "$testdir/keys" firmware/artifacts/ota/sb0.5b.bin "$testdir/package"
bash firmware/ota/test.sh "$testdir/package"
```

The last command needs only the public artifacts and signed package. It never opens a serial port, contacts the bridge or publishes firmware. With `ARCHIVES` set and npm dependencies already installed, it can run without network access.

## How the update works

1. The client requests an image from coordinator endpoint 1 after joining and approximately every six hours on a normal wake. It also accepts matching Image Notify messages. A sleeping device may miss an immediate notification. [Zigbee2MQTT scheduling](https://www.zigbee2mqtt.io/guide/usage/ota_updates.html) lets the bridge wait for the next device query. The ordinary button is never used to approve or trigger an update.
2. The [receiver](../firmware/ota/sb_ota.c) accepts newer versions only, manufacturer 0x1141 and image type 47002. It asks for up to 48 bytes per block. It checks the coordinator, endpoint, transaction number, offset, lengths and version. Temporary 100 ms polling ends on completion, timeout, low power or loss of the network. An interrupted download starts again at offset zero.
3. A 56-byte Zigbee header precedes a manufacturer-specific subelement 0xf001 with a 64-byte SHA-512 digest and a 64-byte Ed25519 signature. The signature covers the first 126 bytes, including the image identity, total size and digest. Subelement 0 contains the padded Telink image and its CRC. The device uses [Monocypher](https://monocypher.org/manual/ed25519) to verify the signed manifest and checks the inner header before the first erase. The private signing key never belongs in firmware or on the bridge.
4. The [board adapter](../firmware/ota/sb_board.c) uses the [Telink dual-slot layout](https://doc.telink-semi.cn/doc/en/software/res/sdk/zigbee/zigbee_sdk_developer_manual_en/). Slots begin at 0x00000 and 0x40000, each capped at 0x34000 bytes. Only the inactive slot is erased. The receiver keeps its boot flag invalid while writing and checks power before each flash operation. The 2.8 V minimum is provisional pending measurements under radio and flash load.
5. The receiver verifies the CRC and signed digest against flash before sending Upgrade End and again before activation. It requires a matching coordinator response with an upgrade delay of at most 60 seconds. It enables the verified slot, disables the old boot flag, then requests a reset. A power loss between those two writes can leave both flags set. The client refuses further erases in that state.

The package includes a local `index.json` and an `.ota` file. The image path in the index is relative to the Zigbee2MQTT data directory. Keep these files private. This is a custom signed format for SB5. A normal stock button cannot use the package.

## What is proven and what remains

- The [host tests](../firmware/ota/test_client.c) exercise the same C receiver against simulated flash in both directions. They inject low voltage, wrong identity, stale versions, packet and signature corruption, failed writes, replayed responses, clock wrap, interruption, a lost marker acknowledgement and readback damage.
- The [integration test](../converter/check_ota.mjs) sends real ZCL frames through the installed herdsman OTA session over pipes. It compares the reconstructed payload with the linked binary and checks the reboot in the flash model.
- The [wired migration model](../firmware/ota/test_bootstrap.py) uses synthetic non-application data. It stages sb0.5a in an empty slot B while preserving sb0.4a in A. Recovery of A's first sector is modelled only while the rest of A is still intact. The first OTA transfer can reuse A. A later recovery would need a separate, complete application restore that preserves live NV and factory data.
- Before hardware deployment, establish a durable owner key with a secure backup, qualify a slot-aware wired writer and recovery path on fresh matching reads, confirm boot from slot B, and test the radio, ADC, watchdog, sleep current and signature timing on the chip. Then verify the first signed transfer, reboot, interview, bindings, actions, reports and rejoin on hardware. A key change currently requires wired reprovisioning.
