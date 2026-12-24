"""Tap-free SWire service for ZG-101ZE. Defaults to a local image check."""
import argparse
import os
from pathlib import Path
import struct
import sys
import time

from bench import Bench, check
from programmer import Target, END, rd, wr, ID, PAUSE
from image_plan import APP, images, IMAGE, validate_candidate
from full_image import digest, run
from inspect_flash import identify


EN, RAIL, READY, OFF, PULSE, LOCK, LOST = (1 << n for n in range(7))


class Service(Bench):
    version = b'P'

    def control(self, op):
        check(0x50 <= op <= 0x55, "Unknown service command")
        result = self.cmd(op, op ^ 255)
        check(len(result) == int(op == 0x50), "Invalid status reply")
        if result:
            return result[0]

    def status(self):
        return self.control(0x50)

    def require(self, mask, expected):
        status = self.status()
        check(status & mask == expected, f"Check wiring and service state (status {status:#04x})")
        return status

    def wait_for(self, mask, expected, timeout=2):
        end = time.monotonic()+timeout
        while time.monotonic() < end:
            if self.status() & mask == expected:
                return
            time.sleep(.01)
        raise ValueError("Power or wake transition timed out")

    def power_on(self):
        self.require(EN | LOCK | RAIL | PULSE, 0)
        self.wait_for(OFF, OFF)
        self.control(0x51)
        self.wait_for(EN | READY, EN | READY)

    def power_off(self):
        self.require(EN | LOCK | PULSE, EN)
        self.control(0x52)
        self.wait_for(OFF | EN, OFF)

    def wake(self):
        self.require(READY | LOCK | PULSE, READY)
        self.control(0x53)
        self.wait_for(READY | PULSE, READY)

    def acquire(self):
        self.require(READY | LOCK | PULSE, READY)
        self.control(0x54)
        self.require(READY | LOCK | LOST, READY | LOCK)

    def release(self):
        self.require(READY | LOCK | LOST, READY | LOCK)
        self.control(0x55)
        self.require(READY | LOCK | LOST, READY)


def prepare(board, mode, pause=True):
    if mode == 'cold':
        board.power_on()
    elif mode == 'wake':
        board.wake()
    elif mode == 'held':
        board.require(LOCK | READY | LOST | PULSE, LOCK | READY)
        return
    else:
        check(mode in ('running','poll','tap'), 'Unknown entry mode')
    board.acquire()
    if mode == 'poll':
        # The FPGA aborts a missing read pulse before reaching the pause frame.
        print('Waiting up to 135 seconds for a scheduled wake. No tap needed.',flush=True)
        try:
            if not wait_awake(board, pause=pause):
                raise ValueError('Missed the wake window. No flash operation attempted.')
        except BaseException:
            if not board.status() & LOST:
                board.release()
            raise


def wait_awake(board, seconds=135, pause=False):
    deadline=time.monotonic()+seconds
    # A Mac/USB round trip can outlast the poll. Couple the transient halt
    # to the read in the same transaction. Never include a flash command.
    request=END+rd(ID,2)+(wr(PAUSE,5) if pause else b'')
    t=Target(board,6)
    while time.monotonic()<deadline:
        try:
            response=t.execute(request,2)
            if response==bytes.fromhex('6255'):
                print("TLSR825x ID at scheduled wake.",flush=True)
                return True
            if pause:
                raise ValueError('Unexpected ID in wake transaction. No flash access.')
        except ValueError as exc:
            if not str(exc).startswith(tuple(f'FPGA status 0x{code:02x}:' for code in range(0x13,0x18))):
                raise
    return False


def runtime(board, timeout=6):
    # Fixed sb0.4a symbols checked against the matching ELF. Only read static
    # key fields and flags. No ctrl register writes or light commands.
    fields = [(ID,2),(0x42e6d,1),(0x43d68,3),(0x43d78,2),(0x43d98,16),
              (0x42dc9,2),(0x42e70,2)]
    msg = END + b''.join(rd(a,n) for a,n in fields)
    expected = struct.pack('<2sBHBHIIII', b'\x62\x55',1,0x204,0,1000,0x3345,0x33d1,0x33e5,0)
    until = time.monotonic()+timeout
    matches = 0
    while time.monotonic() < until:
        for ticks in (6, 7, 9, 12, 27):
            try:
                result = Target(board,ticks).execute(msg,28)
            except ValueError as error:
                if not str(error).startswith(tuple(f'FPGA status 0x{code:02x}:' for code in range(0x13,0x18))):
                    raise
                continue
            if result[:24] != expected or result[25] != 1:
                matches = 0
                continue
            matches += 1
            if matches == 2:
                print('Verified sb0.4a key, handlers and active service window twice.')
                print('Announcement attempted:', result[24]==1)
                if 18 <= result[26] <= 36:
                    print('Bench supply estimate in mV:', result[26]*100)
                return
    raise ValueError('Running sb0.4a could not be confirmed. Do not automatically reflash.')


def reboot(board, target, expect_new):
    board.require(LOCK | READY | LOST, LOCK | READY)
    target.confirm()
    chip = identify(target)
    chip.require_clear()
    check(chip.jedec==bytes.fromhex('c86013'), 'Unexpected flash')
    # Telink 8258 bsp.h mcu_reset(). Physical service uses no OTA or factory reset.
    target.execute(wr(0x6f,0x20))
    target.connected = False
    print("Software reboot requested with power left enabled.")
    try:
        if expect_new:
            time.sleep(3.5)
            runtime(board)
            # Two quick matches alone can occur during a watchdog reset loop.
            t=Target(board,6)
            prior=None
            for sample in range(5):
                data=t.execute(END+rd(ID,2)+rd(0x42250,8)+rd(0x42dca,1)+rd(0x42e70,2),13)
                chip_id,ticks,uptime,opened,voltage,charge=struct.unpack('<2sIIBBB',data)
                check(chip_id==b'\x62\x55' and opened==1 and uptime>=3000 and
                      (prior is None or uptime>prior), 'Unstable startup or stalled event loop')
                prior=uptime
                print('Event loop uptime (ms)',uptime,'battery fields',voltage,charge,flush=True)
                if sample<4:
                    time.sleep(.65)
            check(18<=voltage<=36 and charge<=200,'Battery fields unavailable. Check runtime separately.')
        else:
            print("Stock reset requested. Verify its operation independently.")
    finally:
        board.release()


def confirm_checkpoint(path):
    phrase="ERASE APPLICATION "+path.name[-8:]
    print("Both live reads matched. The next operation can permanently disable this device.")
    return input(f"Type {phrase} to begin > ") == phrase


def main():
    parser=argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('action', nargs='?', default='check',
                        choices=['check','status','backup','watch','reboot','install','restore'])
    parser.add_argument('--stock',type=Path,help='Private directory with stock-A.bin and stock-B.bin')
    parser.add_argument('--entry',choices=['tap','poll','running','wake','held'])
    parser.add_argument('--interrupted',type=Path)
    parser.add_argument('--live',action='store_true')
    args=parser.parse_args()
    action=args.action
    if action=='check':
        validate_candidate(IMAGE.read_bytes())
        print('Local sb0.4a file verified. No hardware accessed.')
        return
    check(args.live and sys.stdin.isatty() and sys.stdout.isatty(), 'Use --live from an interactive terminal')
    check(not args.interrupted or (action=='restore' and (args.interrupted/'state.json').is_file()),
          'Only restore accepts an interrupted session')
    if action=='status':
        with Service() as b:
            print('Service flags',hex(b.status()))
        return
    check(args.entry, 'Select a connection method with --entry')
    check(args.entry!='held' or bool(args.interrupted),'Held lock requires an interrupted restore record')
    check(action!='watch' or args.entry in ('running','wake'), 'Watch requires running or wake')
    phrase=action.upper()
    if action in ('reboot','install','restore'):
        check(args.stock and args.stock.is_dir(),'Set --stock to the private backup directory')
        stock,new=images(args.stock)
        if action!='reboot':
            phrase+=' '+digest(new if action=='install' else stock[:APP])[:12]
    print('Read README.md first. No cell or CP2102. Verify 3.3 V, R8 and hole 4 open.')
    check(input('Type '+phrase+' > ')==phrase,'Cancelled')
    os.umask(0o077)
    with Service() as b:
        prepare(b,args.entry,pause=action!='watch')
        if action=='watch':
            try:
                runtime(b)
            finally:
                b.release()
            return
        t=Target(b)
        t.connect(12 if args.entry=='tap' else 0)
        if action=='backup':
            part=identify(t)
            check(part.jedec==bytes.fromhex('c86013'),'Unexpected flash')
            t.backup()
            b.release()
            print('CPU paused. Unplug USB before changing any wires.')
            return
        if action=='reboot':
            part=identify(t)
            part.require_clear()
            check(part.jedec==bytes.fromhex('c86013'),'Unexpected flash')
            check(t.read(0x76000,8192)==stock[0x76000:0x78000],'Wrong device')
            check(t.read(0,APP)==new,'Expected sb0.4a')
        else:
            run(t,action,phrase,folder=args.stock,previous=args.interrupted,authorize=confirm_checkpoint)
        reboot(b,t,action!='restore')


if __name__=='__main__':
    try:
        main()
    except (ValueError, OSError, EOFError, KeyboardInterrupt) as exc:
        sys.exit(f'Stop. Keep power stable and inspect any checkpoint. {exc}')
