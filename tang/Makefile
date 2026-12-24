RTL = rtl/uart.v rtl/swire.v rtl/top.v
.PHONY: all sim detect load
all: build/bench.fs
build:
	mkdir -p build
build/bench.json: $(RTL) Makefile | build
	yosys -Q -l build/yosys.log -p 'read_verilog -sv $(RTL); synth_gowin -top top -family gw2a -json $@' > /dev/null
build/bench-routed.json: build/bench.json dock.cst
	nextpnr-himbaechel --device GW2A-LV18PG256C8/I7 --vopt family=GW2A-18 --vopt cst=dock.cst --freq 27 --json $< --write $@ -l build/pnr.log -q
build/bench.fs: build/bench-routed.json
	gowin_pack -c -d GW2A-18 -o $@ $<
detect:
	openFPGALoader -b tangprimer20k --detect
load: build/bench.fs
	openFPGALoader -b tangprimer20k --write-sram $<
sim: | build
	iverilog -g2012 -Wall -s tb -o build/test $(RTL) sim/tb.v
	vvp build/test

REPLAY = $(RTL) rtl/observer.v
.PHONY: rehearsal sim-rehearsal
rehearsal: build/rehearsal.fs
build/rehearsal.json: $(REPLAY) Makefile | build
	yosys -Q -l build/rehearsal-yosys.log -p 'read_verilog -sv $(REPLAY); synth_gowin -top rehearsal -family gw2a -json $@' > /dev/null
build/rehearsal-routed.json: build/rehearsal.json rehearsal.cst
	nextpnr-himbaechel --device GW2A-LV18PG256C8/I7 --vopt family=GW2A-18 --vopt cst=rehearsal.cst --freq 27 --json $< --write $@ -l build/rehearsal-pnr.log -q
build/rehearsal.fs: build/rehearsal-routed.json
	gowin_pack -c -d GW2A-18 -o $@ $<
sim-rehearsal: | build
	iverilog -g2012 -Wall -s tb_rehearsal -o build/test-rehearsal $(REPLAY) sim/tb_rehearsal.v
	vvp build/test-rehearsal

.PHONY: service sim-service
service: build/service.fs
build/service.json: $(RTL) rtl/service.v Makefile | build
	yosys -Q -l build/service-yosys.log -p 'read_verilog -sv -DSERVICE $(RTL) rtl/service.v; synth_gowin -top top -family gw2a -json $@' > /dev/null
build/service-routed.json: build/service.json service.cst
	nextpnr-himbaechel --device GW2A-LV18PG256C8/I7 --vopt family=GW2A-18 --vopt cst=service.cst --freq 27 --json $< --write $@ -l build/service-pnr.log -q
build/service.fs: build/service-routed.json
	gowin_pack -c -d GW2A-18 -o $@ $<
sim-service: | build
	iverilog -g2012 -Wall -DSERVICE -s tb_service -o build/test-service $(RTL) rtl/service.v sim/tb_service.v
	vvp build/test-service
