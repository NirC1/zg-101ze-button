"""Generate only the firmware's public verifier key. No private key input."""
import sys
from pathlib import Path

def read_key(path):
    key = bytes.fromhex(Path(path).read_text().strip())
    if len(key) != 32 or len(set(key)) == 1:
        raise ValueError("expected 32 raw Ed25519 public key bytes in hex")
    return key

if __name__ == "__main__":
    print("static const unsigned char sb_public[32] = {" +
          ",".join(map(str, read_key(sys.argv[1]))) + "};")
