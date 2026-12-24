"""Offline only. Never open serial ports or write, copy or upload a dump."""
import argparse
import hashlib
from pathlib import Path
import struct
from check_image import check, require

ROOT = Path(__file__).resolve().parent
IMAGE = ROOT / "artifacts" / "scene_button_0.bin"
EXPECTED = "56de2103119568f9794772ab31741c30f58c1ae4a8cdd069a6f353324177ba99"
TOTAL, SECTOR, APP = 0x80000, 0x1000, 0x20000
SLOTS = (0, 0x8000, 0x20000, 0x40000)
EMPTY = b'\xff' * SECTOR

def slots(data):
    return [p for p in SLOTS if data[p+8:p+12] == b"KNLT"]

def validate_candidate(data):
    check(data)
    require(hashlib.sha256(data).hexdigest() == EXPECTED, "Candidate checksum mismatch")
    require(len(data) <= APP, "Candidate exceeds measured stock sector span")

def validate_stock(a, b):
    require(len(a) == TOTAL and a == b, "Expected two matching 512 KiB reads")
    require(slots(a) == [0], "Unexpected boot layout")
    length = struct.unpack_from("<I", a, 24)[0]
    require(length == 128740 and a[length:0x34000] == b'\xff'*(0x34000-length),
            "Unexpected application boundary or data after application")
    for token in (b"TS004F", b"_TZ3000_ja5osu5g", b"0122052017"):
        require(token in a[:length], "Stock model or build mismatch")
    for start in [0x76000,0x77000]:
        require(a[start:start+SECTOR] != EMPTY, "Expected factory sector missing")
    return length

def model(original, app):
    # Model only completed operations on an in-memory copy. Check flag order
    # after each step. No flash driver, I/O or network is used here.
    require(len(original)==TOTAL and len(app)==APP, "Wrong region length")
    require(slots(original)==[0] and slots(app)==[0], "Ambiguous slot")
    buf = bytearray(original)
    count = 0
    for off in range(0, APP, SECTOR):
        buf[off:off+SECTOR] = EMPTY
        require(not slots(buf), "Unexpected boot flag after simulated erase")
        count += 1
        for start in range(off, off+SECTOR, 64):
            if start == 0:
                continue
            piece = app[start:start+64]
            if piece == EMPTY[:64]:
                continue
            require(buf[start:start+64] == EMPTY[:64], "Model expected erased bytes")
            buf[start:start+64] = piece
            require(not slots(buf), "Early boot flag in model")
            count += 1
    require(buf[64:APP]==app[64:] and buf[APP:]==original[APP:], "Simulated staging mismatch")
    buf[:64] = app[:64]
    require(slots(buf)==[0] and buf==app+original[APP:], "Simulated final image mismatch")
    return bytes(buf),count+1

def compare(folder, image):
    a, b = [folder / f"stock-{name}.bin" for name in "AB"]
    require(not a.samefile(b), "Provide two distinct backup files")
    stock = a.read_bytes()
    length = validate_stock(stock, b.read_bytes())
    validate_candidate(image)
    after, n = model(stock, image.ljust(APP, b'\xff'))
    restored, k = model(after, stock[:APP])
    require(restored == stock, "Simulated rollback mismatch")
    print(f"Stock and candidate lengths {length} and {len(image)} bytes, both in 32 sectors")
    print(f"Simulated replacement and rollback passed ({n} and {k} completed operations)")
    print("All bytes at 0x20000–0x7ffff preserved in the model. No hardware accessed.")

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path,help='Private folder with stock-A.bin and stock-B.bin')
    args = parser.parse_args()
    compare(args.folder.expanduser(), IMAGE.read_bytes())
