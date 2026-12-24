"""Tang Primer 20K, USB UART binary protocol and edge capture."""
import struct
import time
from pathlib import Path
import serial
from serial.tools.list_ports import comports

HZ = 27_000_000
OUT = Path(__file__).resolve().parent / "captures"

def crc(data):
    val = 0
    for byte in data:
        val ^= byte
        for _ in range(8):
            val = ((val << 1) ^ (7 if val & 128 else 0)) & 255
    return val

def check(ok, reason):
    if not ok:
        raise ValueError(reason)

def port_name():
    # Interface 0 is JTAG. Only open interface 1 for the onboard UART.
    names = [p.device for p in comports() if (p.vid,p.pid)==(0x403,0x6010)
             and p.device.endswith("1") and p.serial_number == "FactoryAIOT Pro"]
    check(len(names)==1, f"Expected one Dock UART, found {names}")
    return names[0]

class Bench:
    version = b"1"

    def __enter__(self):
        self.port = serial.Serial(port_name(),115200,timeout=2,write_timeout=1,exclusive=True)
        try:
            time.sleep(.18)
            self.port.reset_input_buffer()
            check(self.cmd(1)==self.version, "Wrong bench version")
        except BaseException:
            self.port.close()
            raise
        return self

    def __exit__(self,*exc):
        self.port.close()

    def cmd(self,op,arg=0,payload=b""):
        msg = bytes([op,arg,len(payload)]) + payload
        packet = b"\xa5\x5a"+msg+bytes([crc(msg)])
        check(self.port.write(packet)==len(packet),"Short USB write")
        head = self.port.read(5)
        check(head[:2]==b"\x5a\xa5" and len(head)==5, f"Missing FPGA header ({head.hex()}). Check SRAM image.")
        status,n = struct.unpack("<BH",head[2:])
        check(n<=16384,"Invalid length")
        data = self.port.read(n+1)
        check(len(data)==n+1 and crc(head[2:]+data[:-1])==data[-1],"Short or corrupt FPGA response")
        if status==32 and op==18:
            print("Capture stopped at the time or memory limit.")
        elif status:
            reason={1:"request CRC error",2:"invalid length or clock",3:"unsupported command",
                    17:"response too large",18:"unknown SWire word",19:"data line stayed low",
                    20:"response pulse missing",21:"ambiguous pulse width",22:"invalid end pulse",
                    23:"response stayed low",25:"service interlock or lost rail"}.get(status,"unexpected result")
            raise ValueError(f"FPGA status 0x{status:02x}: {reason}")
        return data[:-1]

    def trace(self):
        buf=self.cmd(18)
        events=[(word>>4,word&15) for word, in struct.iter_unpack("<I",buf)]
        check(events and events[0][0]==0 and all(a[0]<b[0] for a,b in zip(events,events[1:])),
              "Invalid trace timestamps")
        return events

    def internal(self,ticks=12,n=1):
        self.cmd(64,ticks,bytes([1,0x5a])*n)
        events=self.trace()
        check(len(events)==1+20*n, f"Unexpected edge count {len(events)} (expected {1+20*n})")
        check(all(level==1-(i%2) for i,(_,level) in enumerate(events)), "Incorrect logic levels")
        widths=[b[0]-a[0] for a,b in zip(events[1::2],events[2::2])]
        check(widths==[ticks*(4 if b=='1' else 1) for b in '1010110100'*n], f"Bad pulse widths {widths[:10]}")
        return events
