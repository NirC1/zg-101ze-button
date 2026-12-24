# Validation notes for sb0.4a

The source release targets a single measured ZG-101ZE board. The test unit had a TLSR8258F512ET32, 512 KiB flash, JEDEC ID C8 60 13, stock TS004F build 0122052017, and an active-low PC2 button. The manufacturer string in the custom application is a model discriminator shared across this board family.

## Firmware build

Two independent builds and a clean build from the publication directory produced the same 125,145-byte image. The Linux build ran 46 board simulator cases, 232 upstream regressions, 16,000 clock phases and 100,000 wake intervals. The host tests exercise debounce boundaries, holds, lost connections, the endpoint profile and telemetry. The converter tests check identification, duplicate suppression, incorrect endpoints, units and unknown values.

The earlier sb0.4 build failed at Zigbee initialization. In a size-optimized TC32 build, a dispatch instruction read a 32-bit target from a table of packed shorter offsets. The application clock stalled at 500 ms and the watchdog reset the chip about a second later. This is why the build uses `-fno-jump-tables`. The [image checks](../firmware/check_image.py) verify the replacement branch and the remaining two prebuilt tables. These offsets and the runtime symbol checks in the bench are specific to this exact image. Recalculate and review them when porting.

## Hardware

- The firmware was installed by wire after an earlier custom version. Two full pre-reads, a full staged comparison and two full final reads were consistent. All 384 KiB beyond the application were preserved at programming time. The live stack can change its network storage afterward.
- Fixed 3.3 V with PB7 open allowed two scheduled wake and software reset cycles. The main loop advanced past six seconds on each start. The ADC reported 3300 mV on bench power.
- Zigbee2MQTT 2.14.4 selected the converter after a new manual interview. Home Assistant received voltage and percentage. On a coin cell the voltage varied from 2700 to 2900 mV. Percentage moved between 69% and 82% during testing. Treat it as an estimate.
- The button sent separate single and hold events. Relay reads and direct observation confirmed Toggle and Off close to the relay. Some earlier gestures reached the coordinator while the light did not respond. Several announcements were seen while handling the board. Neither link range nor battery contact was isolated as the sole cause.

## Reproducibility boundary

The public CLI is adapted for a fresh stock backup and a locally built sb0.4a image. Its stock-to-sb0.4a path is tested in a flash model. The exact public CLI has not been run against another physical unit. Do not infer guaranteed recovery from the model.
