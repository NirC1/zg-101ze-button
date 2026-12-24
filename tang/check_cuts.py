"""Rehearse stop points in RAM with real image bytes. No ports, no disk snapshots."""
from bench import check
from full_image import valid_checkpoint
from image_plan import APP, EMPTY, SECTOR, images, steps, staged, slots

def check_direction(before,goal):
    memory=bytearray(before)
    body=staged(goal)
    count=0
    for s in steps(goal):
        idx=32 if s.offset==8 else s.offset//SECTOR
        valid_checkpoint(idx,memory,before,body)
        pos=s.offset
        data=EMPTY if s.erase else s.payload
        if idx==32:
            check(memory[:APP]==body,"Marker submitted before full body")
        # Deterministic interruption after half of each operation and again
        # after completion. The real NOR may fail in more complicated ways.
        for length in (len(data)//2,len(data)):
            memory[pos:pos+length]=data[:length]
            valid_checkpoint(idx,memory,before,body)
            count+=1
            if idx!=32 or length!=len(data):
                check(slots(memory)==[],"Premature marker")
        check(memory[APP:]==before[APP:],"Outside application changed")
    check(memory[:APP]==goal and slots(memory)==[0],"Wrong final application")
    return bytes(memory),count

def check_both(folder):
    original,candidate=images(folder)
    altered,forward=check_direction(original,candidate)
    restored,reverse=check_direction(altered,original[:APP])
    check(restored==original,"Round trip failed")
    print(f"PASS. {forward} installation and {reverse} rollback checkpoints matched the allowed recovery pattern.")
    print("Modeled interrupted operations and verified both images entirely in memory.")

if __name__=="__main__":
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock",type=Path)
    check_both(parser.parse_args().stock.expanduser())
