"""Run only with the isolated rehearsal bitstream. No SWire pin commands."""
from bench import Bench, check
from image_plan import APP, EMPTY, SECTOR, images, steps, staged, MAGIC
from sector import transfer
import time

class Rehearsal(Bench):
    version=b'R'

    def cmd(self,op,arg=0,payload=b''):
        check(op in (1,66,68),"Only internal replay commands allowed")
        return super().cmd(op,arg,payload)

    def decode(self,stream):
        reply=self.cmd(68,27,stream)
        check(reply==stream,"SWire waveform did not reconstruct exactly")
        return reply

def decode_fifo(words):
    # Independent framing check on the words recovered from the pulse train.
    check(words[:28]==bytes.fromhex("015a0000000000b30000008001ff 015a00000000000d0000000001ff"),"FIFO/select")
    check(words[28:38]==bytes.fromhex("015a00000000000c0000"),"SPI register")
    check(words[-30:]==bytes.fromhex("01ff 015a00000000000d0000000101ff 015a0000000000b30000000001ff"),"Deselect/normal mode")
    body=words[38:-30]
    check(len(body)%2==0 and not any(body[::2]),"Invalid data symbols")
    return body[1::2]

def play(board,memory,image,name):
    start=time.monotonic()
    count=erases=0
    # WREN is invariant. Verify it in isolation once for each direction.
    check(decode_fifo(board.decode(transfer([6])))==b'\x06',"Write enable encoding")
    for step in steps(image):
        packet=decode_fifo(board.decode(step.stream()))
        pos=int.from_bytes(packet[1:4],"big")
        check(pos==step.offset and pos<APP,"Unexpected address")
        if packet[0]==0x20:
            check(len(packet)==4 and pos==erases*SECTOR,"Unexpected sector")
            memory[pos:pos+SECTOR]=EMPTY
            erases+=1
        else:
            check(packet[0]==2 and pos//SECTOR==erases-1 or
                  (packet[0]==2 and pos==8 and erases==32),"Unexpected program operation")
            data=packet[4:]
            if pos==8:
                check(memory==staged(image) and data==MAGIC,"Staging failed")
            check(memory[pos:pos+len(data)]==b'\xff'*len(data),"Not erased")
            memory[pos:pos+len(data)]=data
        count+=1
        if count%256==0:
            print(f"{name}  {count} operations checked, {time.monotonic()-start:.1f}s",flush=True)
    check(memory==image and erases==32,"Image reconstruction failed")
    print(f"{name} PASS  {count} operations, {erases} sectors, {len(memory)} bytes, {time.monotonic()-start:.1f}s",flush=True)

def main(folder):
    stock,candidate=images(folder)
    # Only application bytes are sent over the local USB UART. The other
    # 384 KiB, including private Zigbee and factory data, stay on the Mac.
    original=stock[:APP]
    with Rehearsal() as r:
        print("Isolated UART firmware R",r.port.name,flush=True)
        check(r.cmd(66,27,bytes([2,255]))==bytes(range(255)), "Receive path failed")
        memory=bytearray(original)
        play(r,memory,candidate,"Candidate")
        play(r,memory,original,"Stock")
        check(bytes(memory)+stock[APP:]==stock,"Rollback differs from original")
        r.decode(transfer([6]))  # leave no application data in active waveform buffer
    print("PASS. Local model matches both original reads. No external driver in this design.")

if __name__=="__main__":
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock",type=Path)
    main(parser.parse_args().stock.expanduser())
