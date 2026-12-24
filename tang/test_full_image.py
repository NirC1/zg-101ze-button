"""Exercise the actual Target command builder and checkpoint code on a software NOR."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from full_image import run, digest, change, identify, interrupted, Journal
from image_plan import APP, SECTOR, TOTAL, IMAGE, images, Step, steps, staged, MAGIC, EMPTY
from inspect_flash import Chip, PARTS, query
from programmer import Target
from test_bench import Model
from rehearse import decode_fifo, Rehearsal
from test_validation import fixture

def synthetic():
    buf=bytearray(fixture())
    buf[0x76000:0x76008]=b'for-test'
    buf[0x1000:0x1f000]=bytes(range(256))*480
    return bytes(buf)

class FaultModel(Model):
    def __init__(self,data):
        super().__init__()
        self.flash[:]=data
        self.events=[]
        self.cut=None
        self.bad_program=False
        self.bad_enable=False
        self.corrupt_tail=False

    def select(self,value):
        data=bytes(self.buf) if value==1 else b""
        super().select(value)
        if not data:
            return
        op=data[0]
        if op==6 and self.bad_enable:
            self.status=0
        if op in (0x20,2):
            off=int.from_bytes(data[1:4],'big')
            assert off<APP
            self.events.append((op,off))
            if self.cut==len(self.events):
                if op==2:
                    self.flash[off+1]=255
                else:
                    self.flash[off+99]=0
                raise OSError("simulated loss during operation")
            if op==2 and self.bad_program:
                self.flash[off]^=1
            if self.corrupt_tail:
                self.flash[0x3c000]^=1
                self.corrupt_tail=False

class TestImages(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.stock=synthetic()
        for x in 'AB':
            (self.root/f'stock-{x}.bin').write_bytes(self.stock)
        _,self.custom=images(self.root)
        self.model=FaultModel(self.stock)
        self.t=Target(self.model)
        self.t.connected=True
        self.model.reg[0x602]=5

    def invoke(self,direction='install',previous=None):
        goal=self.custom if direction=='install' else self.stock[:APP]
        return run(self.t,direction,f'{direction.upper()} {digest(goal)[:12]}',
                   folder=self.root,root=self.root,previous=previous,progress=lambda _:None,authorize=lambda _:True)

    def test_roundtrip_and_live_counters(self):
        self.model.flash[0x3c003]=89
        old=bytes(self.model.flash)
        log=self.invoke()
        self.assertEqual((log/'preimage.bin').read_bytes(),old)
        self.assertEqual((log/'preimage.bin').stat().st_mode&0o777,0o600)
        self.assertEqual(log.stat().st_mode&0o777,0o700)
        self.assertEqual(self.model.flash,self.custom+old[APP:])
        self.assertEqual(self.model.events[0],(32,0))
        self.assertEqual(self.model.events[-1],(2,8))
        self.assertEqual(len(self.model.events),len(list(steps(self.custom))))
        self.assertIsNone(self.invoke())
        self.model.flash[0x3c003]=104
        self.invoke('restore')
        expected=bytearray(self.stock)
        expected[0x3c003]=104
        self.assertEqual(self.model.flash,expected)
        self.assertEqual(self.model.commands.count(0x20),64)
        self.assertLessEqual(set(self.model.commands),{0x9f,5,6,2,3,32})

    def test_wrong_identity_or_start(self):
        for off in (0,0x76000,0x77000,0x40008,0x22000):
            with self.subTest(off=off):
                self.model.flash[off]^=1
                with self.assertRaises(ValueError):
                    self.invoke()
                self.model.flash[off]^=1
        self.assertNotIn(6,self.model.commands)

    def test_bad_status_or_part(self):
        for mid,lo,hi in [(b'\x85\x60\x13',0,0),(b'\0'*3,0,0),(b'\xc8\x60\x14',0,0),
                (b'\x85\x60\x13',0,64),(b'\x5e\x32\x13',4,0),
                (b'\xc8\x60\x13',1,0),(b'\xc8\x60\x13',2,0),(b'\xc8\x60\x13',128,0)]:
            self.model.mid,self.model.status,self.model.high=mid,lo,hi
            with self.assertRaises(ValueError):
                self.invoke()
        self.assertNotIn(6,self.model.commands)

    def test_identification_read_only(self):
        for mid in PARTS:
            self.model.mid=mid
            self.assertEqual(identify(self.t),Chip(mid,0))
        self.assertLessEqual(set(self.model.commands),{0x9f,5,0x35})
        with self.assertRaises(ValueError):
            query(self.t,6)

    def test_reject_writes(self):
        for step in (Step(-4096),Step(APP),Step(1),Step(1,b'abc'),Step(0,b'X'*64),Step(8,b'X'*4)):
            with self.assertRaises(ValueError):
                change(self.t,step)
        with self.assertRaises(ValueError):
            run(self.t,'install','',folder=self.root)
        with self.assertRaises(ValueError):
            Rehearsal().cmd(65,27,b'')
        self.assertFalse(self.model.commands)

    def test_bad_pair_or_unstable_live(self):
        a=self.root/'stock-A.bin'
        a.write_bytes(self.stock[:-1]+b'X')
        with self.assertRaises(ValueError):
            self.invoke()
        a.write_bytes(self.stock)
        self.model.corrupt=True
        with self.assertRaisesRegex(ValueError,'disagree'):
            self.invoke()
        self.assertNotIn(6,self.model.commands)

    def test_last_confirmation_refused(self):
        with self.assertRaisesRegex(ValueError,"Cancelled"):
            run(self.t,'install','INSTALL '+digest(self.custom)[:12],folder=self.root,
                progress=lambda _:None,root=self.root,authorize=lambda _:False)
        self.assertNotIn(6,self.model.commands)
        self.assertEqual(self.model.flash,self.stock)

    def test_write_enable_failure(self):
        self.model.bad_enable=True
        with self.assertRaisesRegex(ValueError,'latch'):
            self.invoke()
        self.assertEqual(self.model.flash,self.stock)

    def test_no_marker_after_readback_error(self):
        self.model.bad_program=True
        with self.assertRaisesRegex(ValueError,'Readback'):
            self.invoke()
        self.assertEqual(self.model.events,[(32,0),(2,0)])
        self.assertNotEqual(self.model.flash[8:12],MAGIC)

    def test_no_marker_after_tail_error(self):
        self.model.corrupt_tail=True
        with self.assertRaisesRegex(ValueError,'Staged'):
            self.invoke()
        self.assertNotIn((2,8),self.model.events)

    def test_interrupted_recovery(self):
        for point in (1,2,1011,len(list(steps(self.custom)))):
            with self.subTest(point=point):
                self.model.flash[:]=self.stock
                self.model.events=[]
                self.model.cut=point
                old=set(self.root.iterdir())
                with self.assertRaises(OSError):
                    self.invoke()
                self.model.cut=None
                session,=set(self.root.iterdir())-old
                with self.assertRaises(ValueError):
                    self.invoke('restore')
                self.model.flash[0x34010]^=1
                with self.assertRaisesRegex(ValueError,'Non-application'):
                    self.invoke('restore',session)
                self.model.flash[0x34010]^=1
                self.invoke('restore',session)
                self.assertEqual(self.model.flash,self.stock)

    def test_corrupt_checkpoint(self):
        chip=identify(self.t)
        j=Journal(self.root,self.stock,self.custom,chip,'install')
        j.mark(0)
        for off in (4096,0x2800,0x30000):
            self.model.flash[off]^=1
            with self.assertRaises(ValueError):
                interrupted(j.path,self.model.flash,self.stock,self.custom,chip)
            self.model.flash[off]^=1
        (j.path/'preimage.bin').write_bytes(b'corrupt')
        with self.assertRaises(ValueError):
            interrupted(j.path,self.model.flash,self.stock,self.custom,chip)

    def test_previous_session_cannot_install(self):
        with self.assertRaises(ValueError):
            self.invoke('install',self.root)
        self.assertFalse(self.model.commands)

    def test_transport(self):
        for s in steps(self.custom):
            self.assertEqual(decode_fifo(s.stream()),s.spi())
            self.assertLessEqual(len(s.stream()),254)
