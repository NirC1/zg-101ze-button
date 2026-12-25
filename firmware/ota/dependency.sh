#!/usr/bin/env bash
# Extract into the current disposable build directory.
set -euo pipefail
archive=monocypher-4.0.3.tar.gz
if [[ -n "${ARCHIVES:-}" ]]; then
    cp "$ARCHIVES/$archive" .
else
    curl -fsSL "https://monocypher.org/download/$archive" -o "$archive"
fi
expected="40904ada5c7ee4f7741733e38b69a30a4b0561cbffba5ffe7c2dce16136d540251ec0d9056ff606510d3b5b708fb8a40db7e0870d4a0b2dc17ba2bfb880f8965"
python3 - "$expected" "$archive" <<'VERIFY'
import hashlib
import sys
from pathlib import Path

if hashlib.sha512(Path(sys.argv[2]).read_bytes()).hexdigest() != sys.argv[1]:
    raise SystemExit("Unexpected Monocypher archive hash")
print("Monocypher archive verified")
VERIFY
tar -xzf "$archive"
