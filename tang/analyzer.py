"""Capture transitions, estimate UART framing, export a local scope and VCD."""
import argparse
import json
import time
from bisect import bisect_right
from pathlib import Path
from bench import HZ, OUT, Bench, check

BAUDS=(1200,2400,4800,9600,19200,38400,57600,115200,230400,250000,460800,500000,921600,1000000)

def uart(events,ch,baud,end):
    changes=[]
    old=None
    for t,v in events:
        level=(v>>ch)&1
        if old!=level:
            changes.append(t)
            old=level
    first=(events[0][1]>>ch)&1
    def bit(t):
        return first^((bisect_right(changes,t)-1)&1)
    period=HZ/baud
    frames=[]
    bad=0
    limit=0
    for t in changes[1:]:
        if t<limit or bit(t) or t+9.5*period>end:
            continue
        if bit(t+.5*period) or not bit(t+9.5*period):
            bad+=1
            continue
        data=sum(bit(t+(1.5+k)*period)<<k for k in range(8))
        frames.append((t,data))
        limit=t+9.75*period
    return frames,bad

def candidates(events,ch,end):
    # Tolerate inter-frame silence. Reject a repeated single pulse as baud evidence.
    times=[events[0][0]]
    for (t,a),(u,b) in zip(events,events[1:]):
        if (a^b)&(1<<ch):
            times.append(u)
    if len(times)<7:
        return []
    widths=[b-a for a,b in zip(times[1:],times[2:])]
    rows=[]
    for baud in BAUDS:
        dist=[w*baud/HZ for w in widths]
        matches=sum(1 for v in dist if 1<=round(v)<=10 and abs(round(v)-v)<.13)
        if matches<len(widths)*.6 or not any(abs(v-1)<.13 for v in dist):
            continue
        frames,bad=uart(events,ch,baud,end)
        if len(frames)>=2 and bad<len(frames) and len(set(x[1] for x in frames))>=2:
            rows.append((matches-bad,baud,len(frames),bad))
    return sorted(rows,reverse=True)[:3]

def export(events,title,end=None,mask=15,filename=None,*,decode_uart=True):
    OUT.mkdir(mode=0o700,exist_ok=True)
    base=OUT/(filename or time.strftime("%Y%m%d-%H%M%S"))
    end=max(events[-1][0]+1,end or 0)
    report=[]
    for ch in range(4):
        if mask>>ch & 1:
            edges=sum((a^b)>>ch&1 for (_,a),(_,b) in zip(events,events[1:]))
            guesses=candidates(events,ch,end) if decode_uart and not title.startswith("Internal") else []
            print(f"CH{ch}: {edges} transitions", "8N1 candidates: "+str([r[1] for r in guesses]) if guesses else "")
            frames=uart(events,ch,guesses[0][1],end)[0] if guesses else []
            report.append(dict(ch=ch,edges=edges,bauds=[r[1] for r in guesses],frames=frames))
    with base.with_suffix(".vcd").open("w") as out:
        print("$timescale 1ps $end\n$scope module tang $end",file=out)
        for r in report:
            print(f"$var wire 1 {chr(65+r['ch'])} CH{r['ch']} $end",file=out)
        print("$upscope $end\n$enddefinitions $end",file=out)
        for t,v in events:
            print("#"+str(round(t*1e12/HZ)),file=out)
            for r in report:
                print(str(v>>r['ch']&1)+chr(65+r['ch']),file=out)
        print("#"+str(round(end*1e12/HZ)),file=out)
    data=dict(title=title,events=events,channels=report,end=end,hz=HZ)
    page=Path(__file__).with_name("scope.html").read_text().replace("/*DATA*/",json.dumps(data))
    base.with_suffix(".html").write_text(page)
    print(base.with_suffix(".html"))
    return base

def capture(b,seconds,mask):
    check(0<seconds<=9.8 and 1<=mask<=15,"Choose 0–9.8 seconds and mask 1–15")
    b.cmd(16,mask)
    print(f"Armed for {seconds:g} s. The buffer holds 4095 transitions.",flush=True)
    time.sleep(seconds)
    return b.trace()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["check","capture","loopback","pins"])
    parser.add_argument("--seconds",type=float,default=6)
    parser.add_argument("--mask",type=lambda x:int(x,0),default=1)
    args=parser.parse_args()
    with Bench() as b:
        if args.action=="check":
            for ticks in (6,12,27,54,100):
                b.internal(ticks,120)
            export(b.internal(12),"Internal SWire test",mask=1,filename="internal")
            print("Internal test passed. Output disabled.")
        elif args.action=="pins":
            print("CH3..CH0",format(b.cmd(2)[0],"04b"))
        elif args.action=="capture":
            e=capture(b,args.seconds,args.mask)
            export(e,"J14 capture",None if len(e)==4096 else int(args.seconds*HZ),args.mask)
        elif args.action=="loopback":
            check(input("Only 1 kΩ between J14 T8 and P8, no target. Type LOOP > ")=="LOOP","Cancelled")
            b.cmd(65,27,bytes([1,0x5a])*4)
            e=b.trace()
            export(e,"J14 loopback • T8 to P8",mask=1,decode_uart=False)
            falls=[t for t,v in e[1:] if v==0]
            rises=[t for t,v in e[1:] if v==1 and falls and t>falls[0]]
            want=[27*(4 if bit=='1' else 1) for bit in '1010110100'*4]
            check(len(falls)==len(rises)==40 and all(abs(b-a-c)<=2 for a,b,c in zip(falls,rises,want)),
                  "Loopback did not match. Check the connector and resistor.")
            print("40 pulses matched at the external input.")
