// Minimal ZCL OTA client for the 512 KiB ZG-101ZE. No OTA progress in NV.
// Manufacturer subelement 0xf001 authenticates the header and image digest.
#include "sb_ota.h"
#include "sb_public.h"
#include "monocypher-ed25519.h"
#include <string.h>

enum phase { IDLE, QUERY, FETCH, FINISH, DELAY };
enum { NOTIFY=0, QUERY_REQ=1, OFFER=2, BLOCK_REQ=3, BLOCK=5, END_REQ=6, END_RSP=7 };
#define ID (((uint32_t)IMAGE_TYPE << 16u) | 0x1141u)
#define KNLT 0x544c4e4bu
#define SECTOR 4096u
#define PAGE 256u
#define QUERY_INTERVAL (6u * 3600000u)
#define SESSION_LIMIT (45u * 60000u)
#define RETRY_MS 4000u

static struct {
    enum phase phase;
    uint8_t joined, seq, tries;
    uint32_t due, started, next_query, next_notify;
    uint32_t version, total, offset, target;
    uint8_t prefix[SB_PREFIX + 32];
    uint8_t reserved[2];
} s;

static uint16_t le16(const uint8_t *b) {
    return (uint16_t)(b[0] | (uint16_t)b[1] << 8);
}
static uint32_t le32(const uint8_t *b) {
    return le16(b) | ((uint32_t)le16(b+2) << 16);
}
static void put32(uint8_t *b, uint32_t v) {
    for (unsigned i=0; i<4; ++i) b[i] = (uint8_t)(v >> (8*i));
}
static int due(uint32_t now, uint32_t at) { return (int32_t)(now-at) >= 0; }
static int powered(void) {
    uint16_t mv = sb_mv();
    return mv >= SB_MIN_MV && mv <= 3600;
}
static uint32_t word(uint32_t address) {
    uint8_t b[4];
    sb_read(address,b,4);
    return le32(b);
}
static int active_at(uint32_t base) {
    uint8_t h[32];
    sb_read(base,h,sizeof h);
    return le32(h+8)==KNLT && le32(h+2)==FILE_VERSION && le32(h+18)==ID &&
           le32(h+24)>32000 && le32(h+24)<=SB_CAPACITY;
}
static int safe_target(void) {
    return active_at(s.target ^ SB_SLOT_B) && word(s.target+8)!=KNLT &&
           word(0x8008)!=KNLT && word(0x20008)!=KNLT;
}
static int identity(const uint8_t *p) {
    return le32(p)==ID && le32(p+4)==s.version;
}
static int manifest_valid(void) {
    uint8_t *h=s.prefix, *fw=h+SB_PREFIX;
    if (le32(h)!=0x0beef11eu || le16(h+4)!=0x100 || le16(h+6)!=56 ||
        le16(h+8)!=0 || !identity(h+10) || le16(h+18)!=2 ||
        memcmp(h+20,"ZG-101ZE/SB5/v1",16) || le32(h+52)!=s.total ||
        le16(h+56)!=0xf001 || le32(h+58)!=128 || le16(h+190)!=0 ||
        le32(h+192)!=s.total-SB_PREFIX) return 0;
    if (le16(fw)!=0x8058 || le32(fw+2)!=s.version || le16(fw+6)!=0x025d ||
        le32(fw+8)!=KNLT || !le16(fw+12) || le16(fw+12)>0x770 ||
        le16(fw+14)!=0x88 || le32(fw+18)!=ID || le32(fw+24)!=s.total-SB_PREFIX) return 0;
#ifdef SB_MANIFEST_TIMER
    if (!sb_manifest_timer(1)) return 0;
#else
    sb_watchdog();
#endif
    int valid = crypto_ed25519_check(h+126, sb_public, h, 126)==0;
#ifdef SB_MANIFEST_TIMER
    // Always restore the ordinary watchdog before the first erase, even
    // when verification rejects the input. A timing fault stops the update.
    if (!sb_manifest_timer(0)) return 0;
#else
    sb_watchdog();
#endif
    return valid;
}

// Keep ROM boot markers unavailable even if the sender changes payload bytes.
// Hold the first byte of each legacy marker until the full digest is verified.
static const uint32_t legacy[2] = {0x8008, 0x20008};
static int stage(uint32_t pos, const uint8_t *data, uint16_t size) {
    uint8_t page[SB_BLOCK];
    if (size>sizeof page || pos>SB_CAPACITY-size) return 0;
    while (size) {
        uint16_t n=PAGE-(pos%PAGE);
        if (n>size) n=size;
        if (!(pos%SECTOR)) {
            if (!safe_target() || !powered()) return 0;
            sb_erase(s.target+pos);
            if (word(s.target+pos+8)!=0xffffffffu) return 0;
        }
        memcpy(page,data,n);
        if (pos<=8 && 8<pos+n) page[8-pos]=0xff;
        if (!s.target) for (unsigned i=0; i<2; ++i) {
            if (pos<=legacy[i] && legacy[i]<pos+n) {
                s.reserved[i]=page[legacy[i]-pos];
                page[legacy[i]-pos]=0xff;
            }
        }
        if (!powered() || !sb_write(s.target+pos,page,n)) return 0;
        data+=n;
        pos+=n;
        size-=n;
    }
    return 1;
}

static int verify_slot(int restore) {
    crypto_sha512_ctx ctx;
    uint8_t buf[128], digest[64];
    uint32_t length=s.total-SB_PREFIX;
    if (!safe_target() || !powered() || word(s.target+8)!=0x544c4effu) return 0;
    uint32_t crc=0xffffffffu;
    crypto_sha512_init(&ctx);
    for (uint32_t pos=0; pos<length; pos+=sizeof buf) {
        uint16_t n=length-pos<sizeof buf ? length-pos : sizeof buf;
        sb_read(s.target+pos,buf,n);
        if (!pos) buf[8]='K';
        if (!s.target) for (unsigned i=0; i<2; ++i) {
            if (pos<=legacy[i] && legacy[i]<pos+n) {
                unsigned p=legacy[i]-pos;
                if (restore) buf[p]=s.reserved[i];
                if (p+4<=n && le32(buf+p)==KNLT) return 0;
            }
        }
        // Payload ends in a four-byte Telink CRC. The signed length is
        // 4 modulo 16, so the trailer never straddles a 128-byte chunk.
        int last=pos+n==length;
        crc=sb_crc(crc,buf,last ? n-4 : n);
        if (last && crc!=le32(buf+n-4)) return 0;
        crypto_sha512_update(&ctx,buf,n);
        sb_watchdog();
    }
    crypto_sha512_final(&ctx,digest);
    if (memcmp(digest,s.prefix+62,sizeof digest)) return 0;
    if (restore && !s.target) for (unsigned i=0; i<2; ++i) {
        if (legacy[i]<length && (!powered() || !sb_write(legacy[i],s.reserved+i,1))) return 0;
    }
    return 1;
}

static void activate(void) {
    uint8_t enable='K', disable=0;
    if (!verify_slot(0) || !powered() || !safe_target()) return;
    if (!sb_write(s.target+8,&enable,1) || word(s.target+8)!=KNLT) return;
    // Power loss between these operations can leave two valid flags. Never
    // guess which slot is safe to erase if that happens on the next boot.
    if (!powered() || !sb_write((s.target^SB_SLOT_B)+8,&disable,1)) return;
    sb_reset();
}

static int consume(const uint8_t *data, uint16_t n) {
    if (s.offset < sizeof s.prefix) {
        uint16_t take=sizeof s.prefix-s.offset;
        if (take>n) take=n;
        memcpy(s.prefix+s.offset,data,take);
        data+=take;
        s.offset+=take;
        n-=take;
        if (s.offset==sizeof s.prefix) {
            if (!manifest_valid() || !stage(0,s.prefix+SB_PREFIX,32)) return 0;
        }
    }
    if (n && !stage(s.offset-SB_PREFIX,data,n)) return 0;
    s.offset+=n;
    return 1;
}

static void request(uint32_t now) {
    uint8_t p[14]={0};
    put32(p+1,ID);
    put32(p+5,s.phase==QUERY ? FILE_VERSION : s.version);
    put32(p+9,s.offset);
    p[13]=SB_BLOCK;
    s.tries++;
    s.due=now+RETRY_MS;
    if (s.phase==FETCH) s.seq=sb_send(BLOCK_REQ,p,14);
    else s.seq=sb_send(s.phase==QUERY ? QUERY_REQ : END_REQ,p,9);
}
static void stop(uint32_t now) {
    s.phase=IDLE;
    s.next_query=now+QUERY_INTERVAL;
    s.next_notify=now+30000;
}
static void start(uint32_t now) {
    stop(now);
    if (!powered()) return;
    s.target=word(8)==KNLT ? SB_SLOT_B : 0;
    if (!safe_target()) return;
    s.started=now;
    s.phase=QUERY;
    s.tries=0;
    s.offset=0;
    request(now);
}

int sb_polling(void) { return s.phase!=IDLE; }

uint8_t sb_progress(uint32_t *offset, uint32_t *version) {
    int busy=s.phase==FETCH || s.phase==FINISH || s.phase==DELAY;
    *offset=busy ? s.offset : 0xffffffffu;
    *version=busy ? s.version : 0xffffffffu;
    return s.phase==FETCH ? 1 : s.phase==FINISH ? 2 : s.phase==DELAY ? 4 : 0;
}

void sb_tick(uint32_t now, int joined) {
    if (!joined) {
        s.joined=0;
        stop(now);
        return;
    }
    if (!s.joined) {
        s.joined=1;
        s.next_query=now+5000;
        s.next_notify=now;
    }
    if (s.phase==IDLE) {
        if (due(now,s.next_query)) start(now);
    } else if (now-s.started>=SESSION_LIMIT) {
        stop(now);
    } else if (due(now,s.due)) {
        if (s.phase==DELAY) {
            stop(now);
            activate();
        } else if (s.tries >= (s.phase==QUERY ? 2 : 4)) stop(now);
        else request(now);
    }
}

void sb_receive(uint32_t now, uint16_t source, uint8_t endpoint, uint8_t seq,
                uint8_t cmd, const uint8_t *p, uint16_t n) {
    if (!s.joined || source!=0 || endpoint!=1 || !p || !n) return;
    if (cmd==NOTIFY && s.phase==IDLE && due(now,s.next_notify)) {
        if (p[0]>3 || n!=(p[0]==3 ? 10 : 2+2*p[0]) || !p[1] || p[1]>100) return;
        if (p[0]>=1 && le16(p+2)!=0x1141) return;
        if (p[0]>=2 && le16(p+4)!=IMAGE_TYPE) return;
        if (p[0]==3 && le32(p+6)<=FILE_VERSION) return;
        start(now);
        return;
    }
    if (!s.tries || seq!=s.seq || now-s.started>=SESSION_LIMIT) return;
    if (cmd==OFFER && s.phase==QUERY) {
        if (n!=13 || p[0] || le32(p+1)!=ID) { stop(now); return; }
        s.version=le32(p+5);
        s.total=le32(p+9);
        if (s.version<=FILE_VERSION || s.version==0xffffffffu ||
            s.total<=SB_PREFIX+32000 || s.total>SB_PREFIX+SB_CAPACITY ||
            (s.total-SB_PREFIX)%16!=4) { stop(now); return; }
        s.phase=FETCH;
    } else if (cmd==BLOCK && s.phase==FETCH) {
        if (n<15 || p[0] || !identity(p+1) || le32(p+9)!=s.offset ||
            !p[13] || p[13]>SB_BLOCK || n!=14+p[13] || p[13]>s.total-s.offset ||
            !consume(p+14,p[13])) { stop(now); return; }
        if (s.offset==s.total) {
            if (!verify_slot(1)) { stop(now); return; }
            s.phase=FINISH;
        }
    } else if (cmd==END_RSP && s.phase==FINISH) {
        if (n!=16 || !identity(p)) { stop(now); return; }
        uint32_t current=le32(p+8), upgrade=le32(p+12);
        uint32_t delta=upgrade>current ? upgrade-current : 0;
        if (upgrade==0xffffffffu || delta>60) { stop(now); return; }
        s.phase=DELAY;
        s.due=now+delta*1000;
        return;
    } else return;
    s.tries=0;
    s.due=now;
}

#ifdef SB_TEST
void sb_power_loss(void) { memset(&s,0,sizeof s); }
#endif
