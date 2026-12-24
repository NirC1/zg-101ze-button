import unittest
import tempfile
import struct
from pathlib import Path
from unittest.mock import patch, Mock

import service as s
from programmer import Target, rd, END, wr


class ServiceTests(unittest.TestCase):
    def test_default_offline(self):
        with patch('service.Service') as b, patch('sys.argv',['tool']), patch('builtins.print'):
            s.main()
            b.assert_not_called()

    def test_no_implicit_writes(self):
        with patch('service.Service') as b, patch('sys.stdin.isatty',return_value=True), patch('builtins.print'):
            for argv in (['install'],['restore','--live'], ['install','--entry','held','--live']):
                with patch('sys.argv',['tool']+argv), self.assertRaises(ValueError):
                    s.main()
            b.assert_not_called()

    def test_interlocks(self):
        b=s.Service()
        for operation in (b.power_on,b.power_off,b.wake,b.acquire):
            b.cmd=Mock(return_value=bytes([s.LOCK|s.EN|s.READY|s.RAIL]))
            with self.assertRaises(ValueError):
                operation()
            b.cmd.assert_called_once_with(0x50,0xaf)

    def test_power(self):
        b=s.Service()
        status=s.READY|s.EN|s.RAIL
        b.cmd=Mock(side_effect=[bytes([x]) if x is not None else b'' for x in (
            0,s.OFF,None,status,status,None,status|s.PULSE,status,status,None,s.OFF)])
        b.power_on()
        b.wake()
        b.power_off()
        self.assertEqual([c.args[0] for c in b.cmd.call_args_list if c.args[0]!=80],[81,83,82])

    def test_idle_watch_and_wake(self):
        b=Mock()
        b.cmd.side_effect=[ValueError('FPGA status 0x14: missing'),b'\0\0',bytes.fromhex('6255')]
        self.assertTrue(s.wait_awake(b,1))
        for c in b.cmd.call_args_list:
            self.assertEqual(c.args[2],END+rd(s.ID,2))
        b.reset_mock()
        self.assertFalse(s.wait_awake(b,0))
        b.cmd.assert_not_called()

    def test_loss_is_not_a_timeout(self):
        b=Mock()
        b.cmd.side_effect=ValueError('FPGA status 0x19: service interlock or lost rail')
        with self.assertRaisesRegex(ValueError,'0x19'):
            s.wait_awake(b,1)
        b.cmd.assert_called_once()

    def test_in_frame_pause(self):
        b=Mock()
        b.cmd.return_value=bytes.fromhex('6255')
        with patch('builtins.print'):
            self.assertTrue(s.wait_awake(b,1,pause=True))
        b.cmd.assert_called_once_with(65,6,END+rd(s.ID,2)+wr(0x602,5))
        b.cmd.return_value=b'\0\0'
        with self.assertRaisesRegex(ValueError,'Unexpected ID'):
            s.wait_awake(b,1,pause=True)

    def test_runtime(self):
        b=Mock()
        b.cmd.return_value=struct.pack('<2sBHBHIIII4B',b'\x62\x55',1,0x204,0,1000,
                                     0x3345,0x33d1,0x33e5,0,1,1,33,200)
        with patch('builtins.print'):
            s.runtime(b)
        self.assertEqual(b.cmd.call_count,2)
        with self.assertRaises(ValueError):
            s.runtime(b,0)

    def test_reboot_stops_on_wrong_id(self):
        b=Mock()
        t=Mock()
        with patch('service.identify') as identify:
            identify.return_value.jedec=b'bad'
            with self.assertRaises(ValueError):
                s.reboot(b,t,True)
            t.execute.assert_not_called()
            identify.return_value.jedec=bytes.fromhex('c86013')
            with patch('builtins.print'):
                s.reboot(b,t,False)
            t.execute.assert_called_once_with(wr(0x6f,0x20))

    def test_stalled_clock_rejected(self):
        b=Mock()
        t=Mock()
        b.cmd.return_value=struct.pack('<2sIIBBB',b'\x62\x55',8000000,500,1,255,255)
        with patch('service.identify') as ident, patch('builtins.print'), patch('service.time.sleep'), patch('service.runtime'):
            ident.return_value.jedec=bytes.fromhex('c86013')
            with self.assertRaisesRegex(ValueError,'stalled'):
                s.reboot(b,t,True)
            b.release.assert_called_once()
            b.cmd.side_effect=[struct.pack('<2sIIBBB',b'\x62\x55',i*16000,i,1,33,200)
                               for i in range(3500,6000,500)]
            s.reboot(b,t,True)
