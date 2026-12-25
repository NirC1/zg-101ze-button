#ifndef SB_OTA_H
#define SB_OTA_H
#include <stdint.h>

#define SB_SLOT_B    0x40000u
#define SB_CAPACITY  0x34000u
#define SB_PREFIX    196u
#define SB_BLOCK     48u
#define SB_MIN_MV    2800u

// Called from the stack task. Times are unsigned milliseconds, including sleep.
void sb_tick(uint32_t now, int joined);
void sb_receive(uint32_t now, uint16_t source, uint8_t endpoint, uint8_t seq,
                uint8_t command, const uint8_t *payload, uint16_t size);
int sb_polling(void);
uint8_t sb_progress(uint32_t *offset, uint32_t *version);

// Board adapter, replaced by a bounded flash model for host tests.
uint16_t sb_mv(void);
uint32_t sb_crc(uint32_t crc, const uint8_t *data, unsigned n);
uint8_t sb_send(uint8_t command, uint8_t *data, uint8_t len);
void sb_read(uint32_t address, uint8_t *data, uint16_t len);
void sb_erase(uint32_t address);
int sb_write(uint32_t address, uint8_t *data, uint16_t len);
void sb_watchdog(void);
// Preserve the exact historical sb0.5a and sb0.5b builds for recovery.
#if FILE_VERSION >= 0x11033018u
#define SB_MANIFEST_TIMER 1
int sb_manifest_timer(int begin);
#endif
void sb_reset(void);
#ifdef SB_TEST
void sb_power_loss(void);
#endif
#endif
