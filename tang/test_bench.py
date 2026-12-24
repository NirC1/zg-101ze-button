"""Offline tests with a small SWire instruction and SPI flash model."""
import contextlib
import io
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from analyzer import candidates,uart
from programmer import Target, SIZE

class Model:
    def __init__(self):
        self.flash=bytearray(random.Random(92).randbytes(SIZE))
        self.flash[8:12]=b"KNLT"
        self.reg={0x7e:0x62,0x7f:0x55}
        self.buf=None
        self.status=0
        self.high=0
        self.mid=bytes.fromhex('c86013')
        self.commands=[]
        self.corrupt=False
        self.reads=0

    def select(self,value):
        if value==0:
            self.buf=bytearray()
        elif value==1:
            cmd=self.buf[0]
            self.commands.append(cmd)
            addr=int.from_bytes(self.buf[1:4],"big")
            if cmd==6:
                assert len(self.buf)==1 and self.status==0
                self.status=2
            elif cmd==0x20:
                assert self.status==2 and addr%4096==0
                self.flash[addr:addr+4096]=b"\xff"*4096
                self.status=0
            elif cmd==2:
                payload=self.buf[4:]
                assert self.status==2 and (addr%256)+len(payload)<=256
                assert self.flash[addr:addr+len(payload)]==b"\xff"*len(payload)
                self.flash[addr:addr+len(payload)]=payload
                self.status=0
            else:
                assert cmd in (3,5,0x35,0x9f)
            self.buf=None
        else:
            assert value==10

    def cmd(self,op,arg=0,payload=b""):
        if op==2:
            return b"\x01"
        assert op==65 and 6<=arg<=100 and len(payload)<=254
        stream=iter(zip(payload[::2],payload[1::2]))
        output=bytearray()
        for typ,byte in stream:
            assert typ==1
            if byte==255:
                continue
            assert byte==90
            head=bytes(next(stream)[1] for _ in range(4))
            addr=int.from_bytes(head[:3],"big")
            if head[3]:
                kind,n=next(stream)
                assert kind==2
                if addr==12:
                    if self.buf[0]==3:
                        assert self.reg[0xb3]==128 and len(self.buf)==5
                        base=int.from_bytes(self.buf[1:4],"big")
                        output.extend(self.flash[base:base+n])
                        self.reads+=1
                        if self.corrupt and self.reads==3:
                            output[-1]^=1
                    else:
                        assert len(self.buf)==2 and self.buf[1]==0
                        result={5:bytes([self.status]),0x35:bytes([self.high]),0x9f:self.mid}[self.buf[0]]
                        assert len(result)==n
                        output.extend(result)
                else:
                    output.extend(self.reg[addr+i] for i in range(n))
                assert next(stream)==(1,255)
            else:
                for k,v in stream:
                    if k==1:
                        assert v==255
                        break
                    assert k==0
                    if addr==13:
                        self.select(v)
                    elif addr==12:
                        self.buf.append(v)
                    else:
                        assert addr in (0x602,0xb2,0xb3)
                        self.reg[addr]=v
        return bytes(output)

class Tests(unittest.TestCase):
    def setUp(self):
        path=tempfile.TemporaryDirectory()
        self.addCleanup(path.cleanup)
        self.root=Path(path.name)
        self.m=Model()
        self.t=Target(self.m)
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(Path,"home",return_value=self.root))

    def test_backup_no_writes(self):
        self.t.connect()
        folder=self.t.backup()
        self.assertEqual(set(self.m.commands),{3})
        for f in folder.iterdir():
            self.assertEqual(f.read_bytes(),self.m.flash)
            self.assertEqual(f.stat().st_mode&0o777,0o600)

    def test_bad_id(self):
        self.m.reg[0x7e]=0
        with self.assertRaisesRegex(ValueError,"ID"):
            self.t.connect()
        self.assertFalse(self.t.connected)
        self.assertEqual(self.m.commands,[])

    def test_preflight_mismatch(self):
        self.t.connect()
        self.m.corrupt=True
        with self.assertRaisesRegex(ValueError,"disagree"):
            self.t.backup()
        self.assertFalse(list(self.root.iterdir()))

    def test_uart(self):
        payload=b"Hello, Tang!"
        events=[(0,1)]
        t=900
        for b in payload:
            for bit in [0]+[(b>>i)&1 for i in range(8)]+[1]:
                if bit!=events[-1][1]:
                    events.append((t,bit))
                t+=234
        self.assertEqual(bytes(b for _,b in uart(events,0,115200,t)[0]),payload)
        self.assertEqual(candidates(events,0,t)[0][1],115200)
        self.assertFalse(candidates([(0,1),(5,0),(220,1)],0,300))

if __name__=="__main__":
    unittest.main()
