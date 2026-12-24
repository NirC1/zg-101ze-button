"""TLSR8258 SWire via the Dock. Use service.py for live operations."""
from pathlib import Path
import os
import tempfile
import time

from bench import Bench, check
from analyzer import export
SIZE = 512 * 1024

def verify(folder):
    a, b = (folder / f"stock-{n}.bin" for n in ("A", "B"))
    check(a.is_file() and b.is_file() and not a.samefile(b),
            "Need two separate, completed reads.")
    check(a.stat().st_size == b.stat().st_size == SIZE, "Each file must be 524288 bytes.")
    data = a.read_bytes()
    check(data == b.read_bytes(), "The two reads differ. Do not flash.")
    check(len(set(data)) > 16 and data[:SIZE // 2] != data[SIZE // 2:],
            "Blank, repeating or implausible data. Do not flash.")
    offsets = [x for x in (0, 0x8000, 0x20000, 0x40000) if data[x+8:x+12] == b"KNLT"]
    check(offsets, "Matching reads, unknown boot layout. Keep both files for local review.")
    print("Two matching 524288-byte files. Startup marker at",
          ", ".join(f"0x{x:05x}" for x in offsets))
    print("Keep both files private. Restoration remains untested. Stop here.")


END = bytes([1,255])
PAUSE = 0x602
ID = 0x7e
SPEED = 0xb2
FIFO = 0xb3
CS = 0x0d
SPI = 0x0c

def data_words(data):
    return bytes(x for b in data for x in (0,b))

def header(addr, read):
    return bytes([1,0x5a])+data_words(addr.to_bytes(3,"big")+bytes([128 if read else 0]))

def wr(addr, *values):
    return header(addr,False)+data_words(values)+END

def rd(addr,n):
    check(1<=n<=255,"Invalid read length")
    return header(addr,True)+bytes([2,n])+END

def flash_read(offset,n):
    check(0<=offset<SIZE and offset+n<=SIZE,"Outside flash")
    return (wr(FIFO,128)+wr(CS,0)+wr(SPI,3,*offset.to_bytes(3,"big"),0)+wr(CS,10)
            +rd(SPI,n)+wr(CS,1)+wr(FIFO,0))

class Target:
    def __init__(self,board,ticks=27):
        self.board=board
        self.ticks=ticks
        self.connected=False

    def execute(self,stream,n=0):
        check(len(stream)<=254 and len(stream)%2==0,"Instruction buffer overflow")
        reply=self.board.cmd(65,self.ticks,stream)
        check(len(reply)==n,"Incomplete target response")
        return reply

    def confirm(self):
        value=self.execute(rd(PAUSE,1)+rd(ID,2),3)
        check(value==bytes([5,0x62,0x55]),"CPU pause or TLSR825x ID not verified")

    def connect(self,window=0):
        # Only transient CPU control and SWire clock settings. No flash commands here.
        check(self.board.cmd(2)[0]&1, "SWS input is low at idle. Check target power and wiring.")
        pause=wr(PAUSE,5)
        until=time.monotonic()+window
        if window:
            print("One quick button tap now. Release immediately.",flush=True)
        while True:
            self.execute(END+pause*16)
            if time.monotonic()>=until:
                break
        # SWire unit period = divider / clock. Try common chip clocks at this tick rate.
        for mhz in (24,16,32,48):
            div=round(self.ticks*mhz/27)
            if not 1<=div<=127:
                continue
            try:
                val=self.execute(END+pause+wr(SPEED,div)+rd(SPEED,1),1)
            except ValueError as exc:
                if not str(exc).startswith(tuple(f'FPGA status 0x{code:02x}:' for code in range(0x13,0x18))):
                    raise
                print(f"Clock divider {div}: {exc}")
                continue
            if val==bytes([div]):
                self.confirm()
                self.confirm()
                self.connected=True
                print(f"CPU pause and TLSR825x family ID confirmed twice, divider {div}.")
                return
        export(self.board.trace(),"SWS synchronization attempt",mask=1,decode_uart=False)
        raise ValueError("No valid clock reply. No flash read was started.")

    def read(self,offset,n):
        check(self.connected and 0<=offset and offset+n<=SIZE and n>0,"Unverified target or range")
        data=bytearray()
        while len(data)<n:
            if len(data)%16384==0:
                self.confirm()
            length=min(192,n-len(data),16384-len(data)%16384)
            data.extend(self.execute(flash_read(offset+len(data),length),length))
        return bytes(data)

    def backup(self):
        first=self.read(0,256)
        check(first==self.read(0,256),"Test reads disagree.")
        folder=Path(tempfile.mkdtemp(prefix="scene-button-private-",dir=Path.home()))
        print("Private folder",folder)
        for name in ("A","B"):
            data=bytearray()
            for off in range(0,SIZE,16384):
                data.extend(self.read(off,16384))
                print(f"Pass {name}   {len(data)//1024} / 512 KiB",flush=True)
            self.confirm()
            check(data[:256]==first,"First page changed during read")
            with (folder/f"stock-{name}.bin").open("xb") as f:
                os.fchmod(f.fileno(),0o600)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        verify(folder)
        return folder
