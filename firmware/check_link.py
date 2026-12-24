"""Check the target link map and binary rather than relying on the host stub."""
import struct
import subprocess
import sys
from pathlib import Path
from check_image import check,require

def verify(nm,elf,path):
    image=Path(path).read_bytes()
    check(image)
    fields=[line.split() for line in subprocess.check_output([nm,elf],text=True).splitlines()]
    symbols={name:int(addr,16) for row in fields if len(row)==3 for addr,kind,name in [row] if len(addr)==8}
    require(symbols['__start']==0 and symbols['_bin_size_']==len(image), 'slot or image length')
    require(symbols['_ramcode_size_div_16_align_256_']==struct.unpack_from('<H',image,12)[0], 'RAM code length')
    require(0x840000 <= symbols['_start_data_'] <= symbols['_end_data_'] <= symbols['_end_bss_'] < 0x848000, '32 KiB retention overflow')
    require(symbols['_end_bss_'] < symbols['_ram_end_'] < 0x850000, 'stack headroom')
    for key in ['front_up','front_down','front_hold','hal_zigbee_send_cmd_to_bindings',
                'zcl_sendCmd','drv_pm_lowPowerEnter','hal_gpio_init','hal_adc_read_mv','scene_service_active','battery_cluster_update','telink_gpio_reinit_interrupts']:
        require(key in symbols,'missing '+key)
    for key in ['ensure_correct_ota_scheme','move_flash_data','ram_code_flash_erase_sector',
                'ota_init','ota_queryStart','ota_mcuReboot',
                'process_device_type_change','switch_cluster_load_attrs_from_nv']:
        require(key not in symbols,'unexpected '+key)
    print('Link checks passed. Retained BSS end %#x, RAM including stack reserve %#x' %
          (symbols['_end_bss_'],symbols['_ram_end_']))

if __name__=='__main__':
    verify(*sys.argv[1:])
