#!/usr/bin/env bash
# Requires public artifacts only. No server, key material, MQTT or serial port.
set -euo pipefail
ota=$(cd "$(dirname "$0")" && pwd)
images="$ota/../artifacts/ota"
package=$(cd "$1" && pwd)
public="$images/ota-public.hex"
conv="$ota/../../converter"
work=$(mktemp -d "${TMPDIR:-/tmp}/sb5-test.XXXXXXXX")
echo "Host simulation in $work"
cd "$work"
bash "$ota/dependency.sh"
m="$work/monocypher-4.0.3/src"
python3 "$ota/public.py" "$public" > sb_public.h
cc -std=c99 -g -O1 -Wall -Wextra -Werror -fno-omit-frame-pointer \
    -fsanitize=address,undefined -fno-sanitize-recover=all \
    -I. -I"$m" -I"$m/optional" -DFILE_VERSION=0x11033016 -DIMAGE_TYPE=47002 -DSB_TEST \
    "$ota/sb_ota.c" "$ota/test_client.c" "$m/monocypher.c" "$m/optional/monocypher-ed25519.c" -o client
python3 -B "$ota/test_bootstrap.py" "$public"
./client "$images/sb0.5a.bin" "$package/sb5-11033017.ota"
node "$conv/check_converter.mjs"
node "$conv/check_ota.mjs" "$work/client" "$images/sb0.5a.bin" "$package" "$images/sb0.5b.bin" "$public"
