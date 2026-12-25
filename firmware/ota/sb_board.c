#pragma pack(push, 1)
#include "tl_common.h"
#include "zb_api.h"
#include "zcl_include.h"
#include "drivers/drv_flash.h"
#pragma pack(pop)
#include "telink_size_t_hack.h"
#include "hal/adc.h"
#include "hal/timer.h"
#include "sb_ota.h"

#if BOOT_LOADER_MODE || FLASH_PROTECT_ENABLE || ZCL_OTA_SUPPORT
#error "Use only the SB5 client with the unmodified 512 KiB dual-slot layout"
#endif
#if FLASH_ADDR_OF_OTA_IMAGE != SB_SLOT_B || FLASH_OTA_IMAGE_MAX_SIZE != SB_CAPACITY || IMAGE_TYPE != 47002
#error "Unsupported OTA geometry or identity"
#endif

// Client attributes for endpoint 1. Unknown server IEEE or pending image
// values remain all ones. Only the coordinator is eligible as a server.
static addrExt_t server={255,255,255,255,255,255,255,255};
static uint32_t current=FILE_VERSION, offset=0xffffffffu, pending=0xffffffffu;
static uint16_t maker=0x1141, type=IMAGE_TYPE, stack=2, revision=1;
static uint8_t status;
#define READ_ATTR(id,format,field) {id, ZCL_DATA_TYPE_##format, ACCESS_CONTROL_READ, (u8 *)&field}
static const zclAttrInfo_t attrs[] = {
    READ_ATTR(0x0000,IEEE_ADDR,server),
    READ_ATTR(0x0001,UINT32,offset),
    READ_ATTR(0x0002,UINT32,current),
    READ_ATTR(0x0003,UINT16,stack),
    READ_ATTR(0x0004,UINT32,pending),
    READ_ATTR(0x0006,ENUM8,status),
    READ_ATTR(0x0007,UINT16,maker),
    READ_ATTR(0x0008,UINT16,type),
    READ_ATTR(0xfffd,UINT16,revision),
};

void sb_board_tick(uint32_t now, int joined) {
    sb_tick(now,joined);
    status=sb_progress(&offset,&pending);
}

static status_t incoming(zclIncoming_t *in) {
    if (in->hdr.frmCtrl.bf.dir!=ZCL_FRAME_SERVER_CLIENT_DIR ||
        in->hdr.frmCtrl.bf.manufSpec || in->addrInfo.profileId!=HA_PROFILE_ID ||
        in->addrInfo.dstEp!=1) return ZCL_STA_UNSUP_CLUSTER_COMMAND;
    sb_receive(hal_millis(),in->addrInfo.srcAddr,in->addrInfo.srcEp,in->hdr.seqNum,
               in->hdr.cmd,in->pData,in->dataLen);
    return ZCL_STA_SUCCESS;
}

int sb_register(void) {
    return zcl_registerCluster(1,ZCL_CLUSTER_OTA,0,sizeof attrs/sizeof attrs[0],attrs,incoming,NULL)==ZCL_STA_SUCCESS;
}

uint8_t sb_send(uint8_t command, uint8_t *data, uint8_t len) {
    if (command==1 && zb_getExtAddrByNwkAddr(0,server)!=SUCCESS)
        memset(server,0xff,sizeof server);
    epInfo_t dst;
    TL_SETSTRUCTCONTENT(dst,0);
    dst.profileId=HA_PROFILE_ID;
    dst.dstAddrMode=APS_SHORT_DSTADDR_WITHEP;
    dst.dstAddr.shortAddr=0; // OTA server on the coordinator only
    dst.dstEp=1;
    dst.txOptions=APS_TX_OPT_ACK_TX;
    u8 seq=ZCL_SEQ_NUM;
    zcl_sendCmd(1,&dst,ZCL_CLUSTER_OTA,command,TRUE,ZCL_FRAME_CLIENT_SERVER_DIR,
                TRUE,0,seq,len,data);
    return seq;
}
uint16_t sb_mv(void) { return hal_adc_read_mv(); }
void sb_read(uint32_t address, uint8_t *data, uint16_t len) { flash_read(address,len,data); }
void sb_erase(uint32_t address) { flash_erase(address); }
int sb_write(uint32_t address, uint8_t *data, uint16_t len) {
    return flash_writeWithCheck(address,len,data)==TRUE;
}
uint32_t sb_crc(uint32_t crc, const uint8_t *data, unsigned n) {
    return xcrc32(data,n,crc);
}
void sb_watchdog(void) { drv_wd_clear(); }
#ifdef SB_MANIFEST_TIMER
#if CLOCK_SYS_CLOCK_HZ != 24000000
#error "Requalify the manifest watchdog interval for this system clock"
#endif
// TLSR8258 timer control at 0x620. Only bits 16..22 of the watchdog
// capture change. Do not write the adjacent timer status register or
// disable the watchdog. 91 ticks at 2^18 clocks take 0.994 s at 24 MHz.
// 1115 ticks take 12.179 s. A valid manifest took about 3.3 s on this MCU.
int sb_manifest_timer(int begin) {
    const uint32_t mask = FLD_TMR_WD_EN | FLD_TMR_WD_CAPT;
    const uint32_t normal = FLD_TMR_WD_EN | (91u << 9);
    const uint32_t extended = FLD_TMR_WD_EN | (1115u << 9);
    const uint32_t before = begin ? normal : extended;
    const uint32_t after = begin ? extended : normal;

    drv_wd_clear();
    if ((reg_tmr_ctrl & mask) != before) return 0;
    REG_ADDR8(0x622) = (uint8_t)(after >> 16);
    drv_wd_clear();
    return (reg_tmr_ctrl & mask) == after;
}
#endif
void sb_reset(void) { SYSTEM_RESET(); }
