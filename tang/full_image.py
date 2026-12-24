"""Application writer and recovery library. No automatic start or resume.

Write only the 32 application sectors of the identified ZG-101ZE. Capture a
new preimage for each direction. Never replay old network counters. This is
experimental until a spare board has been physically recovered.
"""
from pathlib import Path
import hashlib
import json
import os
import tempfile
import time

from bench import check
from image_plan import APP, TOTAL, SECTOR, EMPTY, MAGIC, staged, steps, slots, images
from inspect_flash import identify, query
from sector import transfer

def digest(data):
    return hashlib.sha256(data).hexdigest()

def save_file(path,data):
    with path.open("xb") as f:
        os.fchmod(f.fileno(),0o600)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())

def sync_folder(path):
    fd=os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def same_device(live,stock):
    # Permit differences only in the two SDK NV banks after a power cycle.
    check(len(live)==TOTAL and len(stock)==TOTAL,"Incomplete image")
    check(live[APP:0x34000]==stock[APP:0x34000] and
          live[0x40000:0x7a000]==stock[0x40000:0x7a000],
          "Unknown device, calibration or alternate slot mismatch")
    check(live[0x76000:0x76008] not in (bytes(8),b'\xff'*8),"Blank identity")

class Journal:
    """Durable checkpoint made before each sector, and before the boot marker."""
    def __init__(self,root,before,goal,chip,direction):
        self.path=Path(tempfile.mkdtemp(prefix='scene-button-session-',dir=root))
        self.base=dict(version=1,direction=direction,chip=chip.jedec.hex(),
                       before=digest(before),goal=digest(goal))
        save_file(self.path/'preimage.bin',before)
        check((self.path/'preimage.bin').read_bytes()==before,"Preimage save failed")
        self.mark(-1)
        sync_folder(self.path.parent)

    def mark(self,sector):
        temp=self.path/'pending.tmp'
        save_file(temp,json.dumps(dict(self.base,sector=sector)).encode())
        os.replace(temp,self.path/'state.json')
        sync_folder(self.path)

def interrupted(session,live,stock,custom,chip):
    """Only the sector whose operation was in progress may be indeterminate."""
    path=Path(session)
    record=json.loads((path/'state.json').read_text())
    pre=(path/'preimage.bin').read_bytes()
    same_device(pre,stock)
    forward,reverse = ('install','restore')
    expected={forward:custom,reverse:stock[:APP]}.get(record.get('direction'))
    check(expected is not None and record.get('version')==1 and
          record.get('before')==digest(pre) and record.get('goal')==digest(expected)
          and record.get('chip')==chip.jedec.hex(), "Wrong recovery record")
    if record['direction']==forward:
        check(pre[:APP]==stock[:APP],"Invalid install preimage")
    check(live[APP:]==pre[APP:], "Non-application data changed during interruption")
    idx=record.get('sector')
    check(type(idx) is int and 0<=idx<=32,"No pending checkpoint")
    valid_checkpoint(idx,live,pre,staged(expected))

def valid_checkpoint(idx,live,pre,body):
    if idx==32:
        check(live[:8]==body[:8] and live[12:APP]==body[12:],"Marker checkpoint mismatch")
    else:
        at=idx*SECTOR
        check(live[:at]==body[:at] and live[at+SECTOR:APP]==pre[at+SECTOR:APP],
              "Damage outside the pending sector")
    check(not any(slot!=0 for slot in slots(live)),"Unexpected alternate boot slot")

def change(t,step):
    """One erase or program request. No retry if a write acknowledgement is lost."""
    stream=step.stream()
    t.confirm()
    check(query(t,5)==b'\x00',"Flash not idle and clear")
    t.execute(transfer([6]))
    check(query(t,5)==b'\x02',"Write enable did not latch")
    t.execute(stream)
    deadline=time.monotonic()+3
    while True:
        flags=query(t,5)[0]
        if flags==0:
            break
        check(flags in (1,3) and time.monotonic()<deadline,"Flash busy, protected or latch stuck")
        time.sleep(.01)
    expected=EMPTY if step.erase else step.payload
    check(t.read(step.offset,len(expected))==expected,
          f"Readback failed at 0x{step.offset:05x}. Stop and inspect checkpoint.")

def run(t,direction,confirmation,*,folder,previous=None,
        root=None,progress=print,authorize=None):
    """Caller supplies a paused Target. A recovery always goes back to stock."""
    reverse = direction == 'restore'
    check(direction in ('install','restore') and t.connected,"Invalid operation or target")
    check(previous is None or reverse,"Interrupted sessions may only restore")
    original,custom=images(folder)
    goal=original[:APP] if reverse else custom
    check(confirmation==f"{direction.upper()} {digest(goal)[:12]}","Missing image-specific confirmation")
    chip=identify(t)
    chip.require_clear()
    check(chip.jedec==bytes.fromhex('c86013'), 'Unexpected flash for the verified ZG-101ZE')
    progress("Checking two complete live reads")
    before=t.read(0,TOTAL)
    same_device(before,original)
    check(t.read(0,TOTAL)==before,"Live reads disagree")
    if before[:APP]==goal:
        progress("Application already matches. Nothing written.")
        return None
    if previous is not None:
        interrupted(previous,before,original,custom,chip)
    else:
        check(before[:APP]==(custom if reverse else original[:APP]),
              "Wrong starting application. Use a matching interrupted-session record.")
    check(identify(t)==chip,"Flash identity or state changed")
    journal=Journal(Path.home() if root is None else root,before,goal,chip,direction)
    progress(f"Private checkpoint {journal.path}")
    check(authorize is not None and authorize(journal.path) is True, "Cancelled before erase")
    # Recheck after disk I/O and operator delay.
    check(t.read(0,SECTOR)==before[:SECTOR] and t.read(0x76000,8192)==before[0x76000:0x78000],
          "Target changed after snapshot")
    body=staged(goal)
    for step in steps(goal):
        if step.erase:
            sector=step.offset//SECTOR
            if sector:
                last=step.offset-SECTOR
                check(t.read(last,SECTOR)==body[last:step.offset],"Previous sector mismatch")
            check(identify(t)==chip,"Flash identification changed")
            journal.mark(sector)
            progress(f"Application sector {sector+1}/32")
        elif step.offset==8:
            check(step.payload==MAGIC and identify(t)==chip,"Invalid commit")
            check(t.read(0,TOTAL)==body+before[APP:],"Staged image mismatch. Boot marker withheld.")
            check(identify(t)==chip,"Flash identity changed before boot marker")
            journal.mark(32)
            progress("Staged application and all preserved bytes verified")
        change(t,step)
    expected=goal+before[APP:]
    for _ in range(2):
        check(identify(t)==chip and t.read(0,TOTAL)==expected,"Final verification failed")
    journal.mark(33)
    progress("Two final reads match. Preserved the current non-application data.")
    return journal.path
