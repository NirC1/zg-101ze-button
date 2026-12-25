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
version=$(node -e 'console.log(require(process.argv[1])[0].fileVersion.toString(16))' "$package/index.json")
# Reproduce both the historic bootstrap and the fixed receiver in slot A.
case "$version" in
    11033017) from=5a; current=0x11033016; to=5b ;;
    11033018) from=5a; current=0x11033016; to=5c ;;
    11033019) from=5c; current=0x11033018; to=5d ;;
    *) echo "Unknown test package version $version" >&2; exit 1 ;;
esac
active="$images/sb0.$from.bin"
echo "Testing sb0.$from to sb0.$to"
cc -std=c99 -g -O1 -Wall -Wextra -Werror -fno-omit-frame-pointer \
    -fsanitize=address,undefined -fno-sanitize-recover=all \
    -I. -I"$m" -I"$m/optional" -DFILE_VERSION="$current" -DIMAGE_TYPE=47002 -DSB_TEST \
    "$ota/sb_ota.c" "$ota/test_client.c" "$m/monocypher.c" "$m/optional/monocypher-ed25519.c" -o client
python3 -B "$ota/test_bootstrap.py" "$public" "$from"
./client "$active" "$package/sb5-$version.ota"
node "$conv/check_converter.mjs"
node "$conv/check_ota.mjs" "$work/client" "$active" "$package" "$images/sb0.$to.bin" "$public"
