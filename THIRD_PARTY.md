# Licensing and dependencies

The [MIT license](LICENSE) applies to this project’s original contributions. It does not change third-party rights. This repository publishes source changes and build tools. It does not distribute vendor SDK archives, link libraries, compilers, firmware binaries, FPGA bitstreams or factory images.

| Component | How this project uses it | Terms and attribution |
| --- | --- | --- |
| [romasku/tuya-zigbee-switch](https://github.com/romasku/tuya-zigbee-switch/tree/c02f5ff50d1b274c2b63c74f7db275b329ae7213) | The build applies [our changes](firmware/firmware.patch) to this revision. The patch contains upstream context. | [Original permission and disclaimer](licenses/tuya-zigbee-switch.txt), reproduced verbatim. |
| [Telink Zigbee SDK V3.7.2.0](https://github.com/telink-semi/telink_zigbee_sdk/tree/V3.7.2.0) | Downloaded separately during the build. The end-device target links the vendor-supplied `libdrivers_8258.a` and `libzb_ed.a`. | Telink Semiconductor. The SDK includes [Apache License 2.0](licenses/Apache-2.0.txt) and a [file list](https://github.com/telink-semi/telink_zigbee_sdk/blob/V3.7.2.0/license_list.txt). Neither of those two prebuilt archives has an entry in that list. Check with the supplier before redistributing linked binaries. |
| TC32 GCC v2.0 toolchain | Separate download with pinned checksum in [build.sh](firmware/build.sh). | Review the terms of the toolchain and runtime libraries separately. No compiler files are included. |
| [Monocypher 4.0.3](https://monocypher.org/download/) | The optional SB5 build downloads the C sources separately for Ed25519 verification and SHA-512. | [CC0-1.0 or BSD-2-Clause](https://monocypher.org/). No library sources are bundled. |
| [zigbee-herdsman](https://github.com/Koenkk/zigbee-herdsman) | OTA session and ZCL codec for offline integration tests. | MIT. Installed via the converter's npm lockfile. |
| [zigbee-herdsman-converters](https://github.com/Koenkk/zigbee-herdsman-converters) | Runtime APIs for the converter and local compatibility tests. | MIT. npm installs this dependency separately. |
| [pySerial](https://github.com/pyserial/pyserial) | Local UART access for the optional Tang bench. | BSD license. Installed separately. |

The Tang implementation uses a vendor-specific SWire interface. Protocol references include [Telink SWire on the wire](https://www.hacst.net/posts/telink-swire-on-the-wire/) and the [pvvx reader](https://github.com/pvvx/TlsrComSwireWriter/blob/042613b1b47a1598856b0ff3e8a133f2918798a5/TLSR825xComFlasher.py). The external reader is not bundled. The [Telink manual](https://doc.telink-semi.cn/doc/en/software/res/sdk/zigbee/zigbee_sdk_developer_manual_en/) documents the chip family and SDK.

Product and protocol names identify compatibility. This project does not grant rights to vendor marks, certification logos, patents or standards documents. Check applicable [Connectivity Standards Alliance guidance](https://csa-iot.org/all-solutions/zigbee/zigbee-faq/) before making product or certification claims.
