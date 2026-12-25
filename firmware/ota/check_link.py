"""Check experimental SB5 builds independently of the deployed image hash."""
from pathlib import Path
import hashlib
import struct
import subprocess
import sys
from public import read_key


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify(nm, elf, path, key, version, name):
    image = Path(path).read_bytes()
    rows = subprocess.check_output([nm, elf], text=True).splitlines()
    syms = {x[2]: int(x[0], 16) for row in rows if len(x := row.split()) == 3 and len(x[0]) == 8}
    require(syms["__start"] == 0 and syms["_bin_size_"] == len(image), "image length")
    require(32000 < len(image) and ((len(image)+15) & ~15)+4 <= 0x34000, "OTA size limit")
    require(image[:2] == b"\x58\x80" and image[8:12] == b"KNLT", "startup vector")
    require(struct.unpack_from("<I",image,24)[0] == len(image), "firmware header")
    require(struct.unpack_from("<I",image,2)[0] == int(version,0), "file version")
    guarded = int(version,0) >= 0x11033018
    require(("sb_manifest_timer" in syms) == guarded, "unexpected manifest timer configuration")
    require(struct.unpack_from("<HH",image,18) == (4417,47002), "manufacturer or image type")
    ram = int.from_bytes(image[12:14], "little")
    require(syms["_ramcode_size_div_16_align_256_"] == ram and image[14:16] == b"\x88\x00"
            and 0 < ram <= 0x770, "RAM code")
    require(0x840000 <= syms["_start_data_"] <= syms["_end_data_"] <= syms["_end_bss_"] < 0x848000,
            "retention RAM")
    require(syms["_end_bss_"] < syms["_ram_end_"] < 0x850000, "stack reserve")
    require(all(image[x:x+4] != b"KNLT" for x in (0x8008, 0x20008)), "legacy boot flag")
    # The sb0.4 reset loop involved a TC32 miscompiled switch. These
    # functions move at link time. Locate them by symbol, never by guessing.
    branch = syms["bdb_task"] + 0x22
    require(image[branch:branch+8] == bytes.fromhex("01aa00c024810980"), "BDB init dispatch")
    for func, delta, count in [("tl_zbMacMcpsDataIndicationHandler", 0x380, 10),
                                ("apsTxEventPost", 0x94, 6)]:
        start = syms[func]
        end = start + delta
        table = struct.unpack_from("<I", image, end)[0]
        require(table+count*4 <= len(image), "branch table outside image")
        for pc in struct.unpack_from(f"<{count}I", image, table):
            require(start <= pc < end and pc%2 == 0, "bad jump target in "+func)
    require(read_key(key) in image, "public key")
    require(b"ja5osu5g;TS004F-SB5;SC2u;M;\0" in image and ("1.1.3-"+name).encode() in image, "profile")
    for part in (b";BC2u;", b";SB6u;", b";BB6u;", b";IC4i;", b";BTB5;"):
        require(part not in image, "unexpected peripheral or reset assignment")
    for symbol in ("front_up front_down front_hold hal_zigbee_send_cmd_to_bindings zcl_sendCmd "
                   "drv_pm_lowPowerEnter hal_gpio_init hal_adc_read_mv scene_service_active "
                   "battery_cluster_update telink_gpio_reinit_interrupts sb_register sb_tick sb_receive "
                   "crypto_ed25519_check crypto_sha512_update flash_writeWithCheck").split():
        require(symbol in syms, "missing "+symbol)
    for symbol in ("ensure_correct_ota_scheme move_flash_data ram_code_flash_erase_sector "
                   "ota_init ota_queryStart ota_mcuReboot process_device_type_change "
                   "switch_cluster_load_attrs_from_nv crypto_ed25519_sign crypto_ed25519_key_pair").split():
        require(symbol not in syms, "unexpected "+symbol)
    print(f"{name} size: {len(image)}, BSS end {syms['_end_bss_']:#x}, "
          f"RAM end {syms['_ram_end_']:#x}, SHA256 {hashlib.sha256(image).hexdigest()}")


if __name__ == "__main__":
    verify(*sys.argv[1:])
