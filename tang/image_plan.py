"""ZG-101ZE application region. No device I/O or full-chip write path."""
from dataclasses import dataclass
from pathlib import Path
import sys
from bench import check
from sector import SECTOR, transfer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"firmware"))
from validate import APP, TOTAL, IMAGE, EMPTY, validate_candidate, validate_stock, slots

MAGIC = b"KNLT"
CHUNK = 64

def read_pair(folder):
    paths = [folder/f"stock-{key}.bin" for key in "AB"]
    check(all(p.is_file() and not p.is_symlink() and p.stat().st_size == TOTAL
              for p in paths) and not paths[0].samefile(paths[1]), "Need two distinct 512 KiB files")
    a, b = (p.read_bytes() for p in paths)
    validate_stock(a, b)
    return a

def images(folder):
    original = read_pair(folder)
    raw = IMAGE.read_bytes()
    validate_candidate(raw)
    return original, raw.ljust(APP,b"\xff")

@dataclass(frozen=True)
class Step:
    offset: int
    payload: bytes = b""

    @property
    def erase(self):
        return not self.payload

    def spi(self):
        check(0 <= self.offset < APP, "Outside application")
        if self.erase:
            check(self.offset%SECTOR==0, "Erase alignment")
        else:
            check((self.offset%CHUNK==0 and len(self.payload)==CHUNK)
                  or (self.offset==8 and self.payload==MAGIC), "Program alignment or size")
            check(self.offset!=0 or self.payload[8:12]==b'\xff'*4, "Early boot marker")
        return bytes([0x20 if self.erase else 2])+self.offset.to_bytes(3,"big")+self.payload

    def stream(self):
        stream=transfer(self.spi())
        check(len(stream)<=254,"FPGA instruction memory limit")
        return stream

def staged(app):
    check(len(app)==APP and slots(app)==[0],"Invalid application")
    return app[:8]+b"\xff"*4+app[12:]

def steps(app):
    """Invalidate sector zero first. The marker is its own final operation."""
    body=staged(app)
    for addr in range(0,APP,SECTOR):
        yield Step(addr)
        for pos in range(addr,addr+SECTOR,CHUNK):
            part=body[pos:pos+CHUNK]
            if part != b"\xff"*CHUNK:
                yield Step(pos,part)
    yield Step(8,MAGIC)
