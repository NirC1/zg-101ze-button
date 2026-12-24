"""Read-only Tang preflight. The MCU is temporarily paused. No flash mutations."""
from dataclasses import dataclass
from bench import check
from programmer import wr, rd, FIFO, CS, SPI

# JEDEC bus order, from Telink SDK V3.7.2.0 chip_8258/flash/flash_mid13*.h.
PARTS = {
    bytes.fromhex("5e3213"): ("ZB25WD40B",0x1c),
    bytes.fromhex("514013"): ("MD25D40D",0x1c),
    bytes.fromhex("856013"): ("P25Q40L/P25D40SU",0x407c),
    bytes.fromhex("c86013"): ("GD25LD40C/E",0x1c),
    bytes.fromhex("eb6013"): ("TH25D40UA/LA",0x407c),
}

def query(target, opcode):
    check(target.connected and opcode in (0x9f,0x05,0x35), "Unsupported probe")
    n=3 if opcode==0x9f else 1
    stream=(wr(FIFO,128)+wr(CS,0)+wr(SPI,opcode,0)+wr(CS,10)
            +rd(SPI,n)+wr(CS,1)+wr(FIFO,0))
    return target.execute(stream,n)

@dataclass(frozen=True)
class Chip:
    jedec: bytes
    status: int

    def require_clear(self):
        check(self.jedec in PARTS,"Unrecognized 512 KiB flash")
        check(not (self.status & 3),"Busy or write enable already set")
        check(not (self.status & PARTS[self.jedec][1]),"Flash protection set. No unlock attempted.")
        check(self.status==0,"Non-default status. Review before programming.")

def identify(t):
    def once():
        t.confirm()
        mid=query(t,0x9f)
        check(mid in PARTS,f"Unsupported or unreadable JEDEC ID {mid.hex()}")
        lo=query(t,0x05)[0]
        hi=query(t,0x35)[0] if PARTS[mid][1]>255 else 0
        return Chip(mid,(hi<<8)|lo)
    chip=once()
    check(chip==once(),"Chip ID or status changed")
    return chip

def describe(chip):
    print(f"JEDEC {chip.jedec.hex()}  {PARTS[chip.jedec][0]}  status 0x{chip.status:04x}",flush=True)
