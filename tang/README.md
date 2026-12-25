# Tang Primer 20K bench

> [!WARNING]
> This writer supports **sb0.4a only**. It cannot install or restore the larger SB5 builds. If your button has an OTA receiver, see [signed updates and recovery limits](../docs/ota.md) before connecting a programmer.

This experimental programmer targets the [tested board and stock build](../docs/validation.md). A different ZG-101ZE may have different wiring, flash layout or firmware. A failed erase can leave the device unbootable. Physical recovery after an interruption is untested.

## Prepare offline

Build [sb0.4a](../README.md#build-and-check) first. If using a separate programming computer, place your verified build at `firmware/artifacts/scene_button_0.bin` on that machine. The bench tests use this file and synthetic flash data.

Install Icarus Verilog, Yosys, nextpnr-himbaechel with Gowin support, Apicula (`gowin_pack`) and openFPGALoader. From this directory run the following commands.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
make sim sim-service sim-rehearsal service
python -B -m unittest -q test_bench test_full_image test_service
python service.py check
```

Use the **service** build for the following steps. The default Makefile target and `make load` are for a different analyzer design. The [port filter](bench.py) expects one FTDI 0403:6010 with serial string `FactoryAIOT Pro` and a UART device name ending in 1, as seen on the tested Mac. Check local device enumeration if detection fails. Interface 0 is JTAG.

## Connect with power removed

Use a Dock with known safe startup pin states. A saved FPGA design can run before the temporary one loads. Leave the button disconnected if you are unsure. Disconnect peripherals sharing J14. Remove the coin cell, CP2102 and USB before wiring. Keep the cell out for the entire session.

![Fixed 3.3 V service wiring with separate SWS and rail-sense resistors](../docs/wiring.svg)

Face the red switches to the right and the USB connectors down. Count from the left on the rightmost two-row socket. Check the [button orientation](../README.md#button-pinout) before soldering.

| J14 | Signal | Connection |
| --- | --- | --- |
| Top 1 | 3V3 | Square hole 1 and one end of a 1 kΩ sense resistor |
| Top 2 | GND | Hole 2 and one end of a 10 kΩ resistor |
| Top 4 | P8 | Hole 3 directly |
| Bottom 4 | T8 | Hole 3 through a **separate** 1 kΩ resistor |
| Bottom 5 | R8 | Junction of the sense resistor and the 10 kΩ resistor |

Leave holes 4 and 5, T6 and T7 open. Check continuity and rule out a short between supply and ground. The fixed supply stays on while USB is connected. Never power the button from an FPGA output. Connect USB-JTAG and check for +3.3 V across the battery contacts and about +3.0 V at R8 relative to ground. Disconnect if the readings are wrong.

Load the temporary SRAM image after each USB power cycle. Never reload while a session is active.

```sh
openFPGALoader -b tangprimer20k --write-sram build/service.fs
python service.py status --live
```

Expect idle flags `0x6`. The FPGA checks the R8 logic level. Only a meter can verify the actual voltage here.

## Save the factory image

Use a private, unsynced home directory. Flash data and recovery files can contain network credentials. Keep them off GitHub. A tap can actuate a bound light.

```sh
python service.py backup --entry tap --live
```

Confirm in the terminal and tap once when prompted. The tool pauses the CPU, reads 512 KiB twice and compares the files. After a successful backup the CPU stays paused. Unplug USB. Keep the printed folder and a secure second copy. Set the variable below to the actual folder, then run the offline checks.

```sh
STOCK="$HOME/scene-button-private-REPLACE_ME"
python ../firmware/validate.py "$STOCK"
python check_cuts.py "$STOCK"
```

Stop on any mismatch. The second check models partial operations in both directions. It cannot reproduce every power failure.

## Install and verify

Allow at least 20 minutes of stable power. Keep the computer awake. Reconnect USB, verify voltages, reload the service image and check idle flags as above.

```sh
python service.py install --stock "$STOCK" --entry tap --live
```

Read the image-specific prompt and tap once on cue. Two complete live reads must match. Record the private session directory before confirming the erase. The tool replaces only the first 128 KiB. It verifies the staged contents before writing the boot marker, checks the entire flash twice, then requests a software reboot and checks the running application. Look for advancing uptime and a plausible battery sample.

For a later software reboot on sb0.4a, the following command waits up to 135 seconds for a scheduled wake. It verifies the application and device before rebooting. No tap or hole 5 connection is needed.

```sh
python service.py reboot --stock "$STOCK" --entry poll --live
```

After a successful session, confirm idle status, unplug USB and disconnect every lead before installing the coin cell. Follow the [Zigbee2MQTT checks](../README.md#zigbee2mqtt-and-home-assistant).

## Recovery limits

To intentionally return a working sb0.4a unit to its own stock application, use the same wiring and preflight checks. This preserves current non-application sectors. It cannot undo changes to network state.

```sh
python service.py restore --stock "$STOCK" --entry poll --live
```

**If programming stops after erasure begins, keep power stable.** Do not reload the FPGA, disconnect the target, rerun installation or edit a checkpoint. Inspect the last terminal output and the private session's `state.json`. Sector −1 precedes the erase. Sector 33 means verification completed. Neither is a pending recovery.

Only consider the following command for a pending sector 0 through 32 with the original CPU still paused, service lock held (`0x26`), no rail loss and the matching session directory. The tool compares the live contents to the recorded preimage and expected progress before allowing a new restore. It does not resume installation.

```sh
SESSION="$HOME/scene-button-session-REPLACE_ME"
python service.py restore --stock "$STOCK" --entry held --interrupted "$SESSION" --live
```

If power was lost, the lock disappeared, the button rebooted or a check fails, stop. This procedure does not establish recovery from those states. Never substitute a dump from another device.
