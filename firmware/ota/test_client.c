// The host and the chip compile the same receiver. Model only radio, time,
// power and SPI NOR. Assertions here apply to every write and sector erase.
#include "sb_ota.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint8_t flash[0x80000], before[0x80000], initial[SB_CAPACITY];
static uint8_t image[SB_PREFIX+SB_CAPACITY], packet[80], tx[16];
static uint32_t now, active, target, size, raw, sent, erases, writes, resets;
static uint32_t offered_version;  // Keep fixed while tests corrupt header bytes.
static uint8_t seq, command;
static int low, broken, stuck, lost_ack;
static uint32_t le32(const uint8_t *b) {
    return b[0] | (uint32_t)b[1]<<8 | (uint32_t)b[2]<<16 | (uint32_t)b[3]<<24;
}
static void put(uint8_t *p, uint32_t v) {
    for (unsigned i=0; i<4; ++i) p[i]=(uint8_t)(v>>(8*i));
}
static int flag(uint32_t addr) { return !memcmp(flash+addr+8,"KNLT",4); }
uint16_t sb_mv(void) { return low ? 2799 : 3000; }
uint32_t sb_crc(uint32_t crc, const uint8_t *data, unsigned n) {
    while (n--) {
        crc^=*data++;
        for (unsigned i=0;i<8;++i) crc=(crc>>1) ^ ((crc&1) ? 0xedb88320u : 0);
    }
    return crc;
}
void sb_watchdog(void) {}
#ifdef SB_MANIFEST_TIMER
static int extended,fail_enter,fail_leave;
static unsigned auth_started,auth_finished;
int sb_manifest_timer(int begin) {
    if (begin) {
        assert(!extended);
        if (fail_enter) return 0;
        extended=1;
        auth_started++;
        return 1;
    }
    assert(extended);
    extended=0;
    auth_finished++;
    return !fail_leave;
}
#endif
void sb_reset(void) { assert(!flag(active) && flag(target)); resets++; }
void sb_read(uint32_t a, uint8_t *p, uint16_t n) {
    assert(a+n<=sizeof flash);
    memcpy(p,flash+a,n);
}
void sb_erase(uint32_t a) {
#ifdef SB_MANIFEST_TIMER
    assert(!extended && auth_started==auth_finished && auth_finished>0);
#endif
    assert(!low && a>=target && a+4096<=target+SB_CAPACITY && !(a%4096));
    assert(a==target+4096*erases && flag(active) && !flag(target));
    if (!stuck) memset(flash+a,0xff,4096);
    erases++;
}
int sb_write(uint32_t a, uint8_t *p, uint16_t n) {
    assert(!low && n && a/256==(a+n-1)/256);
    if (a==active+8) assert(n==1 && p[0]==0 && flag(target));
    else assert(a>=target && a+n<=target+SB_CAPACITY && flag(active));
    if (broken) return 0;
    for (unsigned i=0; i<n; ++i) {
        flash[a+i] &= p[i];
        assert(flash[a+i]==p[i]);
    }
    assert(!flag(0x8000) && !flag(0x20000));
    writes++;
    if (lost_ack && a==target+8 && n==1) return 0;
    return 1;
}
uint8_t sb_send(uint8_t cmd, uint8_t *data, uint8_t len) {
    assert((cmd==1 || cmd==3 || cmd==6) && len==(cmd==3 ? 14 : 9));
    assert(data[0]==0 && le32(data+1)==0xb79a1141u);
    assert(le32(data+5)==(cmd==1 ? FILE_VERSION : offered_version));
    memcpy(tx,data,len);
    command=cmd;
    ++sent;
    return ++seq;
}

static uint32_t load(const char *path, uint8_t *p, size_t max) {
    FILE *fp=fopen(path,"rb");
    assert(fp);
    size_t n=fread(p,1,max,fp);
    assert(n && !ferror(fp) && fgetc(fp)==EOF);
    fclose(fp);
    return (uint32_t)n;
}
static void boot(uint32_t base) {
    active=base;
    target=base^SB_SLOT_B;
    sb_power_loss();
    memset(flash,0x5a,sizeof flash);
    memcpy(flash+active,initial,raw);
    memcpy(before,flash,sizeof flash);
    low=broken=stuck=lost_ack=0;
    sent=erases=writes=resets=seq=command=0;
    now=0xfffff800u; // first automatic query crosses the 32-bit clock wrap
    sb_tick(now,1);
}
static void query(void) {
    sb_tick(now+=4999,1);
    assert(!sent);
    sb_tick(++now,1);
    assert(command==1 && sb_polling());
}
static void receive(uint8_t cmd, uint8_t *p, uint16_t n) {
    sb_receive(now,0,1,seq,cmd,p,n);
    sb_tick(now+=100,1);
}
static void offer(uint32_t version, uint32_t length) {
    uint8_t p[13]={0};
    memcpy(p+1,image+10,4);
    put(p+5,version);
    put(p+9,length);
    receive(2,p,sizeof p);
}
static void begin(uint32_t base) {
    boot(base);
    query();
    offer(le32(image+14),size);
    assert(command==3 && le32(tx+9)==0);
    uint32_t offset, version;
    assert(sb_progress(&offset,&version)==1 && offset==0 && version==le32(image+14));
}
static unsigned make_block(unsigned limit) {
    uint32_t pos=le32(tx+9);
    assert(command==3 && tx[13]==SB_BLOCK && pos<size && flag(active) && !flag(target));
    unsigned n=size-pos>limit ? limit : size-pos;
    packet[0]=0;
    memcpy(packet+1,tx+1,12);
    packet[13]=n;
    memcpy(packet+14,image+pos,n);
    return 14+n;
}
static void transfer(unsigned limit) {
    while (sb_polling() && command==3) {
        unsigned n=make_block(limit);
        receive(5,packet,n);
        assert(sent<size+20);
    }
}
static void end(uint32_t seconds) {
    assert(command==6 && flag(active) && !flag(target));
    uint8_t p[16]={0};
    memcpy(p,image+10,8);
    put(p+12,seconds);
    receive(7,p,sizeof p);
}
static void rejected(void) {
    assert(!resets && !sb_polling() && flag(active) && !flag(target));
    assert(!memcmp(flash+active,before+active,SB_CAPACITY));
    if (!erases) assert(!memcmp(before,flash,sizeof flash));
}
static void success(void) {
    assert(resets==1 && !flag(active) && flag(target) && !sb_polling());
    assert(!memcmp(flash+target,image+SB_PREFIX,size-SB_PREFIX));
    assert(erases==(size-SB_PREFIX+4095)/4096);
    before[active+8]=0;
    memcpy(before+target,flash+target,erases*4096);
    assert(!memcmp(before,flash,sizeof flash));
}
static void tests(void) {
#ifdef SB_MANIFEST_TIMER
    begin(SB_SLOT_B); fail_enter=1; transfer(48); fail_enter=0; rejected();
    assert(!erases && !extended && !auth_started);
    begin(SB_SLOT_B); fail_leave=1; transfer(48); fail_leave=0; rejected();
    assert(!erases && !extended && auth_finished==1);
    begin(SB_SLOT_B); image[126]^=1; transfer(24); image[126]^=1; rejected();
    assert(!erases && !extended && auth_started==2 && auth_finished==2);
    puts("PASS watchdog setup failure, restore failure and signature rejection before erase");
#endif
    boot(0); low=1; sb_tick(now+=5000,1); rejected();
    boot(0); memcpy(flash+target+8,"KNLT",4); sb_tick(now+=5000,1);
    assert(!sent && !erases && flag(0) && flag(SB_SLOT_B));
    boot(0); flash[2]^=1; sb_tick(now+=5000,1); assert(!sent && !writes);
    boot(0); query(); sb_tick(now+=4000,1); assert(sent==2); sb_tick(now+=4000,1); rejected();
    sb_tick(now+=21600000,1); assert(sent==3 && command==1);
    boot(0); query(); uint8_t no=0x98; receive(2,&no,1); rejected();
    uint8_t notify[]={0,100};
    sb_tick(now+=30001,1);
    sb_receive(now,1,1,0,0,notify,2); sb_receive(now,0,2,0,0,notify,2); assert(sent==1);
    sb_receive(now,0,1,0,0,notify,2); assert(sent==2 && command==1);
    sb_tick(now,0); rejected();
    boot(0); query(); offer(FILE_VERSION,size); rejected();
    boot(0); query(); offer(FILE_VERSION-1,size); rejected();
    boot(0); query(); offer(FILE_VERSION+1,SB_PREFIX+SB_CAPACITY+4); rejected();
    boot(0); query(); offer(FILE_VERSION+1,0); rejected();
    begin(0); sb_receive(now,0,1,seq-1,5,packet,make_block(48)); assert(sent==2);
    sb_tick(now+=4000,1); assert(sent==3 && !le32(tx+9));
    unsigned n=make_block(48); packet[9]++; receive(5,packet,n); rejected();
    begin(0); n=make_block(48); receive(5,packet,n-1); rejected();
    begin(0); n=make_block(48); packet[1]++; receive(5,packet,n); rejected();
    begin(0); n=make_block(48); packet[13]=49; receive(5,packet,n+1); rejected();
    begin(0); sb_tick(now+=2700000,1); rejected();
    const unsigned bad[]={0,6,10,14,20,52,56,62,126,189,190,192,196,202,204,214,220};
    for (unsigned i=0;i<sizeof bad/sizeof *bad;++i) {
        begin(0);
        image[bad[i]]^=1;
        transfer(47);
        image[bad[i]]^=1;
        assert(!erases); rejected();
    }
    begin(0); stuck=1; transfer(48); rejected();
    begin(0); broken=1; transfer(48); rejected();
    begin(0); image[size-1]^=1; transfer(48); image[size-1]^=1; rejected();
    begin(0); transfer(48); end(0xffffffffu); rejected();
    begin(0); transfer(48); end(1); flash[target+88]^=1; sb_tick(now+=1000,1); rejected();
    begin(0); transfer(48); end(1); low=1; sb_tick(now+=1000,1); rejected();
    for (unsigned base=0; base<=SB_SLOT_B; base+=SB_SLOT_B) {
        begin(base);
        for (int i=0;i<100;++i) receive(5,packet,make_block(47));
        assert(writes && erases>=2);
        low=1; receive(5,packet,make_block(47)); rejected();
        begin(base);
        for (int i=0;i<100;++i) receive(5,packet,make_block(47));
        sb_power_loss(); rejected();
        sb_tick(now,1); sb_tick(now+=5000,1);
        offer(le32(image+14),size);
        assert(command==3 && !le32(tx+9));
        erases=0;
        transfer(37);
        end(1);
        sb_tick(now+=899,1); assert(!resets); sb_tick(++now,1); success();
        begin(base); transfer(48); end(1); sb_tick(now+=901,1); success();
        // A failure between marker operations leaves both flags intact.
        begin(base); transfer(48); end(1); lost_ack=1; sb_tick(now+=901,1);
        assert(flag(0) && flag(SB_SLOT_B) && !resets);
        unsigned old=sent;
        sb_power_loss(); sb_tick(now,1); sb_tick(now+=5000,1);
        assert(sent==old && !sb_polling());
    }
    puts("PASS signed download in both directions, cold restart, page and sector boundaries, clock wrap, retry, abort, voltage, readback and flash isolation");
}

// Exchange raw ZCL frames with the pinned Zigbee2MQTT dependency over pipes.
static void bridge(void) {
    // The initial wired install runs in B. The next wireless install runs in A.
    boot(FILE_VERSION==0x11033018 ? 0 : SB_SLOT_B);
    flash[target+8]=0;
    memcpy(flash+target+9,"NLT",3);
    memcpy(before,flash,sizeof flash);
    query();
    char line[256];
    while (!resets) {
        unsigned count=sent;
        printf("11%02x%02x",seq,command);
        for (int i=0;i<(command==3 ? 14 : 9);++i) printf("%02x",tx[i]);
        puts(""); fflush(stdout);
        assert(fgets(line,sizeof line,stdin));
        size_t len=strcspn(line,"\r\n");
        assert(len>=8 && !(len%2) && len/2<=sizeof packet);
        for (size_t i=0;i<len/2;++i) {
            unsigned b;
            assert(sscanf(line+i*2,"%2x",&b)==1);
            packet[i]=(uint8_t)b;
        }
        assert((packet[0]&15)==9 && packet[1]==seq);
        receive(packet[2],packet+3,(uint16_t)(len/2-3));
        if (command==6 && packet[2]==7) sb_tick(now+=1000,1);
        assert(resets || sent>count);
    }
    success();
    puts("RESET");
}

int main(int argc,char **argv) {
    assert(argc==3 || argc==4);
    raw=load(argv[1],initial,sizeof initial);
    size=load(argv[2],image,sizeof image);
    assert(raw>32000 && size>SB_PREFIX+32000 && le32(image+52)==size);
    offered_version=le32(image+14);
    assert(le32(initial+2)==FILE_VERSION && offered_version>FILE_VERSION);
    if (argc==4) bridge(); else tests();
    return 0;
}
