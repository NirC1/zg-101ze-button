"""Negative checks with synthetic data, no device files needed."""
import unittest
import struct
from validate import APP, IMAGE, TOTAL, model, validate_candidate, validate_stock

def fixture():
    data = bytearray(b'\xff' * TOTAL)
    data[8:12] = b'KNLT'
    struct.pack_into('<I',data,24,128740)
    msg = b'TS004F _TZ3000_ja5osu5g 0122052017'
    data[64:64+len(msg)] = msg
    for p in [0x34000,0x76000,0x77000,0x7a000]:
        data[p]=1
    return bytes(data)

def flip(data,p):
    v = bytearray(data)
    v[p] ^= 1
    return bytes(v)

class OfflineChecks(unittest.TestCase):
    def test_candidate(self):
        image=IMAGE.read_bytes()
        validate_candidate(image)
        for off in (0,2,8,14,18,20,24,24000,0x7986,0x129ec+2,0x17f88+2,0x1e640,0x1e668,len(image)-1):
            with self.subTest(offset=off), self.assertRaises(ValueError):
                validate_candidate(flip(image,off))
        for bad in (image[:-1],image+b'\x00',image+b'\xff'*APP):
            with self.assertRaises(ValueError):
                validate_candidate(bad)

    def test_wrong_board_or_dump(self):
        data=fixture()
        validate_stock(data,data)
        for off in (8,24,64,0x20000,0x33fff,0x76000,0x77000):
            wrong=flip(data,off)
            if off in (0x76000,0x77000):
                wrong=data[:off]+b'\xff'+data[off+1:]
            with self.subTest(offset=off), self.assertRaises(ValueError):
                validate_stock(wrong,wrong)
        with self.assertRaises(ValueError):
            validate_stock(data,flip(data,0x7ffff))
        with self.assertRaises(ValueError):
            validate_stock(data[:-1],data[:-1])

    def test_slots(self):
        data=fixture()
        for pos in [0x8000,0x20000,0x40000]:
            wrong = data[:pos+8]+b'KNLT'+data[pos+12:]
            with self.assertRaises(ValueError):
                validate_stock(wrong,wrong)

    def test_round_trip(self):
        stock=fixture()
        candidate=IMAGE.read_bytes().ljust(APP,b'\xff')
        converted,_=model(stock,candidate)
        self.assertEqual(converted[APP:],stock[APP:])
        restored,_=model(converted,stock[:APP])
        self.assertEqual(restored,stock)
        with self.assertRaises(ValueError):
            model(stock,candidate+b'X')

if __name__ == '__main__':
    unittest.main()
