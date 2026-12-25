#!/usr/bin/env bash
# Build and test in a fresh folder. No serial, MQTT, HA or flashing operations.
set -euo pipefail
export SOURCE_DATE_EPOCH=1798070400 TZ=UTC
kit=$(cd "$(dirname "$0")" && pwd)
commit=c02f5ff50d1b274c2b63c74f7db275b329ae7213
work=$(mktemp -d "${TMPDIR:-/tmp}/sb0-build.XXXXXXXX")
echo "Working directory $work"
cd "$work"
if [[ -z "${UPSTREAM:-}" ]]; then
    git init -q base
    git -C base fetch --depth 1 https://github.com/romasku/tuya-zigbee-switch.git "$commit"
    UPSTREAM="$work/base"
fi
mkdir source
git -C "$UPSTREAM" archive "$commit" src tests Makefile NVM_MIGRATIONS_VERSION VERSION LICENSE | tar -x -C source
if [[ -n "${ARCHIVES:-}" ]]; then
    cp "$ARCHIVES/sdk.zip" "$ARCHIVES/compiler.tar.bz2" .
else
    curl -fsSL https://github.com/telink-semi/telink_zigbee_sdk/archive/refs/tags/V3.7.2.0.zip -o sdk.zip
    curl -fsSL https://shyboy.oss-cn-shenzhen.aliyuncs.com/readonly/tc32_gcc_v2.0.tar.bz2 -o compiler.tar.bz2
fi
sha256sum --check <<'SUMS'
77ca35173fc9d6c4fc8a6f6a97bd601d66c7a607a5c89e3012c138736ae0c049  sdk.zip
33b854be3e3db3dba4b4dacdda2cd4ea1c94dfd4d562864a095956de7991b430  compiler.tar.bz2
SUMS
mkdir -p source/telink_tools/toolchain
tar -xjf compiler.tar.bz2 -C source/telink_tools/toolchain
python3 -m zipfile -e sdk.zip extracted
mv extracted/*/tl_zigbee_sdk source/telink_tools/sdk
cd source
patch --fuzz=0 -p1 < "$kit/firmware.patch"
cp "$kit/scene_button_0.h" src/zigbee/
cp "$kit/scene_clock.h" src/telink/hal/
cp "$kit/simulator_cases.py" tests/test_scene_button_0.py
gcc -std=c99 -Wall -Werror -Isrc -DHAL_TELINK -DSCENE_BUTTON_0 "$kit/test_timer.c" -o timer_test
./timer_test
make -s stub/build stub/build_end_device
make -C src/stub build_end_device BUILD_DIR=../../build/sb0 'HOST_CC=gcc -DSCENE_BUTTON_0'
python3 -m pytest -q tests/test_scene_button_0.py
python3 -m pytest -q tests --ignore=tests/test_scene_button_0.py
# TC32 GCC 4.5 predates SOURCE_DATE_EPOCH support. Pin the Basic cluster's
# date to the original release before enforcing the unchanged binary hash.
sed -i 's/__DATE__/SB0_BUILD_DATE/g' src/zigbee/build_date.h
sed -i '1i#define SB0_BUILD_DATE "Dec 24 2026"' src/zigbee/build_date.h
make -C src/telink -j4 build CPPFLAGS=-DSCENE_BUTTON_0 DEVICE_TYPE=end_device IMAGE_TYPE=47002 VERSION_STR=1.1.3-sb0.4a FILE_VERSION=0x11033015 FIRMWARE_BASENAME=scene_button_0 'CONFIG_STR=ja5osu5g;TS004F-SB0;SC2u;M;'
python3 "$kit/check_image.py" build/telink/bin/scene_button_0.bin
python3 "$kit/check_link.py" telink_tools/toolchain/tc32/bin/tc32-elf-nm build/telink/scene_button_0.elf build/telink/bin/scene_button_0.bin
# Pin the exact image validated on the board.
image=build/telink/bin/scene_button_0.bin
echo "56de2103119568f9794772ab31741c30f58c1ae4a8cdd069a6f353324177ba99  $image" | sha256sum -c -
mkdir -p "$kit/artifacts"
cp "$image" "$kit/artifacts/scene_button_0.bin"
cd "$kit"
python3 -B -m unittest -q test_validation
echo "Verified local image: $kit/artifacts/scene_button_0.bin"
if [[ -n "${OTA_PUBLIC_KEY:-}" ]]; then
    (cd "$work/source" && bash "$kit/ota/build.sh")
fi
