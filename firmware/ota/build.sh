#!/usr/bin/env bash
# Run from build.sh after validating sb0.4a, in its disposable source tree.
set -euo pipefail
ota=$(cd "$(dirname "$0")" && pwd)
out="$ota/../artifacts/ota"
bash "$ota/dependency.sh"
patch --fuzz=0 -p1 < "$ota/client.patch"
# Build the changed endpoint in a separate host simulator and rerun the
# original behavioural tests, changing only the expected model attributes.
make -C src/stub build_end_device BUILD_DIR=../../build/sb5 'HOST_CC=gcc -DSCENE_BUTTON_0'
sed -e 's|build/sb0/|build/sb5/|g' -e '/assert /s/TS004F-SB0/TS004F-SB5/g' \
    "$ota/../simulator_cases.py" > tests/test_scene_button_5.py
python3 -m pytest -q tests/test_scene_button_5.py
hal=src/telink/hal
cp monocypher-4.0.3/src/{monocypher,optional/monocypher-ed25519}.{c,h} "$hal/"
cp "$ota"/{sb_board.c,sb_ota.c,sb_ota.h} "$hal/"
python3 "$ota/public.py" "$OTA_PUBLIC_KEY" > "$hal/sb_public.h"
mkdir -p "$out"
cp "$OTA_PUBLIC_KEY" "$out/ota-public.hex"
for build in 5a 5b 5c 5d; do
    case "$build" in
        5a) ver=0x11033016 ;;
        5b) ver=0x11033017 ;;
        5c) ver=0x11033018 ;;
        5d) ver=0x11033019 ;;
    esac
    name=sb0.$build
    make -C src/telink -j4 build BUILD_DIR="../../build/$name" \
        CPPFLAGS=-DSCENE_BUTTON_0 DEVICE_TYPE=end_device IMAGE_TYPE=47002 \
        VERSION_STR="1.1.3-$name" FILE_VERSION="$ver" FIRMWARE_BASENAME="$name" \
        'CONFIG_STR=ja5osu5g;TS004F-SB5;SC2u;M;'
    python3 "$ota/check_link.py" telink_tools/toolchain/tc32/bin/tc32-elf-nm \
        "build/$name/$name.elf" "build/$name/bin/$name.bin" "$OTA_PUBLIC_KEY" "$ver" "$name"
    cp "build/$name/bin/$name.bin" "$out/"
done
