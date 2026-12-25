"""Model a first install in slot B and wired recovery. No device or dump I/O."""
from pathlib import Path
import hashlib
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from validate import validate_candidate, slots, TOTAL, SECTOR, EMPTY, require

public_file = ROOT/"artifacts/ota/ota-public.hex"
build = "5a"
versions = {"5a": 0x11033016, "5c": 0x11033018}
B = 0x40000
LIMIT = 0x34000


def model(pre, second_read, raw, expected_digest, key):
    require(len(pre) == TOTAL and pre == second_read, "preimage mismatch")
    original_length = struct.unpack_from("<I", pre, 24)[0]
    validate_candidate(pre[:original_length])
    require(slots(pre) == [0], "ambiguous boot flags")
    require(pre[original_length:LIMIT] == b"\xff"*(LIMIT-original_length), "extra data in slot A")
    require(pre[B:B+LIMIT] == b"\xff"*LIMIT, "occupied slot B")
    require(hashlib.sha256(raw).digest() == expected_digest, "bootstrap digest")
    require(32000 < len(raw) <= LIMIT and raw[:2] == b"\x58\x80" and slots(raw) == [0],
            "invalid bootstrap size or marker")
    require(struct.unpack_from("<I", raw, 24)[0] == len(raw) and
            struct.unpack_from("<I", raw, 2)[0] == versions[build] and
            struct.unpack_from("<HH", raw, 18) == (4417,47002) and
            b"ja5osu5g;TS004F-SB5;SC2u;M;\0" in raw and f"1.1.3-sb0.{build}".encode() in raw and
            len(key) == 32 and key in raw, "wrong bootstrap identity")

    # Slot B is erased and has never held user data in this specific model.
    # A bootable A must survive every staging step including the readback.
    buf = bytearray(pre)
    pending = raw[:8]+b"\xff"+raw[9:]
    for pos in range(0,len(raw),64):
        data = pending[pos:pos+64]
        buf[B+pos:B+pos+len(data)] = data
        require(slots(buf) == [0], "early activation")
    require(buf[B:B+len(raw)] == pending and buf[:B] == pre[:B], "staging verify")
    buf[B+8] = ord("K")
    require(slots(buf) == [0,B] and buf[B:B+len(raw)] == raw, "activation verify")
    buf[8] = 0
    require(slots(buf) == [B] and buf[LIMIT:B] == pre[LIMIT:B] and
            buf[B+LIMIT:] == pre[B+LIMIT:], "non-application region changed")
    return buf


def recover(buf, first_sector):
    # Only valid before a wireless download has overwritten slot A. Never
    # rewind live network state. A flag cannot be re-enabled by writing a 1.
    require(slots(buf) == [B] and len(first_sector)==SECTOR, "recovery state")
    candidate = first_sector + bytes(buf[SECTOR:LIMIT])
    length = struct.unpack_from("<I", candidate, 24)[0]
    validate_candidate(candidate[:length])
    require(candidate[length:] == b"\xff"*(LIMIT-length), "slot A already reused")
    buf[:SECTOR] = EMPTY
    buf[:SECTOR] = first_sector[:8]+b"\xff"+first_sector[9:]
    require(slots(buf)==[B], "early recovery marker")
    buf[8] = ord("K")
    require(slots(buf)==[0,B], "recovery verify")
    buf[B+8] = 0
    require(slots(buf)==[0], "recovery activation")


class Bootstrap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        original = (ROOT/"artifacts/scene_button_0.bin").read_bytes()
        cls.raw = (ROOT/f"artifacts/ota/sb0.{build}.bin").read_bytes()
        cls.pre = original.ljust(LIMIT,b"\xff")+b"\x37"*(B-LIMIT)+b"\xff"*LIMIT+b"\xa5"*(TOTAL-B-LIMIT)
        cls.digest = hashlib.sha256(cls.raw).digest()
        cls.key = bytes.fromhex(Path(public_file).read_text().strip())

    def test_boot_and_recovery_preserve_live_nv(self):
        buf = model(self.pre, bytes(bytearray(self.pre)), self.raw, self.digest, self.key)
        buf[0x7a032] ^= 1
        recover(buf,self.pre[:SECTOR])
        self.assertEqual(buf[:B],self.pre[:B])
        self.assertEqual(buf[0x7a032],self.pre[0x7a032]^1)

    def test_changed_preimage_occupied_storage_wrong_key_or_bad_hash(self):
        occupied = self.pre[:B+4]+b"\x00"+self.pre[B+5:]
        for a,b,key,digest in [(self.pre,occupied,self.key,self.digest),
                               (occupied,occupied,self.key,self.digest),
                               (self.pre,self.pre,b"?"*32,self.digest),
                               (self.pre,self.pre,self.key,b"?"*32)]:
            with self.assertRaises(ValueError):
                model(a,b,self.raw,digest,key)

    def test_refuse_stale_recovery_after_reuse(self):
        buf = model(self.pre,self.pre,self.raw,self.digest,self.key)
        buf[0x3020] ^= 1
        with self.assertRaises(ValueError):
            recover(buf,self.pre[:SECTOR])


if __name__ == "__main__":
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        public_file = sys.argv.pop(1)
    if len(sys.argv) > 1 and sys.argv[1] in versions:
        build = sys.argv.pop(1)
    unittest.main()
