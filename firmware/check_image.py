"""Structural checks for the address-zero ZG-101ZE candidate."""
import hashlib
from pathlib import Path
import struct
import sys

def require(ok, message):
    if not ok:
        raise ValueError(message)

def check(data):
    require(32000 < len(data) <= 0x20000, 'image outside application slot')
    require(data[:2] == b'\x58\x80' and data[8:12] == b'KNLT', 'unexpected startup vector')
    require(struct.unpack_from('<I',data,24)[0] == len(data), 'header size mismatch')
    require(struct.unpack_from('<I',data,2)[0] == 0x11033015, 'file version mismatch')
    require(struct.unpack_from('<HH',data,18) == (4417,47002), 'wrong manufacturer or image type')
    require(data[14:16] == b'\x88\x00' and 0 < int.from_bytes(data[12:14],'little') * 16 <= 0x7700, 'RAM load field')
    require(all(data[off+8:off+12]!=b'KNLT' for off in (0x8000,0x20000)), 'ambiguous startup flag')
    require(b'ja5osu5g;TS004F-SB0;SC2u;M;\0' in data and b'1.1.3-sb0.4a' in data, 'board profile missing')
    for part in (b';BC2u;',b';SB6u;',b';BB6u;',b';IC4i;',b';BTB5;'):
        require(part not in data, 'unexpected peripheral or reset assignment')

    check_dispatch(data)

def check_dispatch(data):
    # Check the cold-start BDB_STATE_INIT branch in the pinned sb0.4a link.
    # The TC32 -Os defect previously loaded two packed offsets as one address.
    require(data[0x7986:0x798e] == bytes.fromhex('01aa00c024810980'),
            'missing direct branch for BDB_STATE_INIT')
    for ptr,n,start,end in [(0x129ec,10,0x1266c,0x129ec),(0x17f88,6,0x17ef4,0x17f88)]:
        table=struct.unpack_from('<I',data,ptr)[0]
        require(table+4*n<=len(data), 'jump table outside flash image')
        for pc in struct.unpack_from('<%dI'%n,data,table):
            require(start<=pc<end and pc%2==0, 'invalid SDK branch destination')

if __name__=='__main__':
    image=Path(sys.argv[1]).read_bytes()
    check(image)
    print(f'Checked {len(image)} bytes, SHA256 {hashlib.sha256(image).hexdigest()}')
