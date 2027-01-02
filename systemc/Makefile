CXX ?= g++
CXXFLAGS ?= -O2 -g
LOCAL_SC := $(abspath build/deps/usr)
ifneq ($(wildcard $(LOCAL_SC)/include/systemc),)
SC_LIB := $(LOCAL_SC)/lib/x86_64-linux-gnu
SC_FLAGS ?= -I$(LOCAL_SC)/include -L$(SC_LIB) -Wl,-rpath,$(SC_LIB) -lsystemc
else
SC_FLAGS ?= $(shell pkg-config --cflags --libs systemc 2>/dev/null || echo -lsystemc)
endif
SOURCES = main.cpp core.cpp
HEADERS = $(wildcard *.hpp)
V = ../npc/vsrc
RTL = $(wildcard $(V)/*_pkg.sv) $(filter-out %_pkg.sv,$(wildcard $(V)/*.sv $(V)/*.v))
VFLAGS = --cc --top-module ysyx_25120302 --prefix Vcpu --public-flat-rw \
         --timescale 1ns/1ns --no-timing -Wno-WIDTHCONCAT -Wno-UNOPTFLAT -I$(V) "-DRESET_PC=32'h80000000"
.PHONY: all check lockstep deps
all: build/rv32sc

deps:
	bash install-systemc.sh

build/rv64sc build/npc64/Vcpu build/cache64/Vcpu: XLEN_FLAGS = -DNPC_RV64
build/rv64imsc: XLEN_FLAGS = -DNPC_RV64 -DNPC_RV64M
build/rv64imsc: experiments/divider/muldiv_timing.hpp
build/rv32sc build/rv64sc build/rv64imsc: $(SOURCES) $(HEADERS) Makefile
	mkdir -p build
	$(CXX) -std=c++17 $(CXXFLAGS) $(XLEN_FLAGS) -Wall -Wextra -Wpedantic $(SOURCES) $(SC_FLAGS) -o $@

build/npc/Vcpu build/npc64/Vcpu: ARCH = NPC
build/cache/Vcpu build/cache64/Vcpu: ARCH = YSYXSOC
build/npc/Vcpu build/cache/Vcpu build/npc64/Vcpu build/cache64/Vcpu: $(RTL) $(V)/params.vh $(SOURCES) rtl.cpp $(HEADERS) Makefile
	mkdir -p $(@D)
	verilator $(VFLAGS) $(XLEN_FLAGS) -DARCH_$(ARCH) --Mdir $(@D) $(RTL) \
	  --exe $(abspath $(SOURCES) rtl.cpp) --build -j 2 \
	  -CFLAGS "-std=c++17 $(XLEN_FLAGS) -DLOCKSTEP -DREF_$(ARCH) $(filter -I%,$(SC_FLAGS))" \
	  -LDFLAGS "$(filter-out -I%,$(SC_FLAGS))"

lockstep: build/npc/Vcpu build/cache/Vcpu
check: all lockstep
	bash tests/check.sh

.PHONY: regression
regression: check
	bash tests/regression.sh

.PHONY: rv64 check64 regression64
rv64: build/rv64sc build/npc64/Vcpu build/cache64/Vcpu
check64: rv64
	bash tests/check64.sh
regression64: check64
	bash tests/regression64.sh

.PHONY: rv64im check64im regression64im
rv64im: build/rv64imsc
check64im: rv64im check-memory check-dcache check-interval check-l1d check-btb check-jal check-gshare check-predictors check-loop check-banks check-rob check-rob-wb check-commit
	bash tests/check64im.sh
regression64im: check64im
	bash tests/regression64im.sh

.PHONY: check-memory replay-icache
check-memory: rv64im
	python3 tests/check_memory.py

build/icache-replay/Vicache_replay: tests/icache_replay.sv $(V)/AXI_IF.sv $(V)/ICACHE.sv $(V)/params.vh
	mkdir -p $(@D)
	verilator --binary -j 2 -UVERILATOR -Wno-WIDTHCONCAT --top-module icache_replay --Mdir $(@D) \
	    -I$(V) $(V)/AXI_IF.sv $(V)/ICACHE.sv tests/icache_replay.sv

replay-icache: check-memory build/icache-replay/Vicache_replay
	for name in warm patch array rows; do \
	    build/icache-replay/Vicache_replay +trace=build/memory/$$name.bus || exit 1; \
	done

.PHONY: check-dcache check-capacity check-workloads mcf-test
check-dcache: rv64im
	python3 tests/check_dcache.py
check-capacity: rv64im
	python3 tests/check_dcache.py --capacity
check-workloads: rv64im
	python3 workloads/run.py io
	python3 workloads/run.py bzip2
mcf-test: rv64im
	python3 workloads/run.py 429.mcf

.PHONY: check-interval bench-int bench-int-base check-l1d bench-l1d
check-l1d: rv64im
	python3 tests/check_l1d.py
bench-l1d: rv64im
	python3 -B workloads/bench/run.py --l1d --jobs $(BENCH_JOBS)

.PHONY: check-btb bench-btb
check-btb: rv64im
	python3 tests/check_btb.py
bench-btb: rv64im
	python3 -B workloads/bench/run.py --btb --jobs $(BENCH_JOBS)

.PHONY: check-jal bench-jal
check-jal: rv64im
	python3 tests/check_jal.py
bench-jal: rv64im
	python3 -B workloads/bench/run.py --jal --jobs $(BENCH_JOBS)

.PHONY: check-gshare bench-gshare
check-gshare: rv64im
	python3 -B tests/check_gshare.py
bench-gshare: rv64im
	python3 -B workloads/bench/gshare.py --jobs $(BENCH_JOBS)

.PHONY: check-predictors bench-predictors
check-predictors: rv64im
	python3 -B tests/check_predictors.py
bench-predictors: rv64im
	python3 -B workloads/bench/predictors.py --jobs $(BENCH_JOBS)

.PHONY: check-loop bench-loop
check-loop: rv64im
	python3 -B tests/check_loop.py
bench-loop: rv64im
	python3 -B workloads/bench/loop.py --jobs $(BENCH_JOBS)

.PHONY: check-banks bench-banks
check-banks: rv64im
	python3 -B tests/check_banks.py
bench-banks: rv64im
	python3 -B workloads/bench/banks.py --jobs $(BENCH_JOBS)

.PHONY: check-rob bench-rob rob-demo
build/rob/queue-test: tests/shadow_rob_test.cpp shadow_rob.hpp rob.hpp model.hpp
	mkdir -p $(@D)
	$(CXX) -std=c++17 $(CXXFLAGS) -Wall -Wextra -Wpedantic -DNPC_RV64 -DNPC_RV64M -I. $< -o $@
check-rob: rv64im build/rob/queue-test
	build/rob/queue-test
	python3 -B tests/check_rob.py
rob-demo: check-rob
	python3 -B tests/rob_demo.py
bench-rob: rv64im
	python3 -B workloads/bench/rob.py --jobs $(BENCH_JOBS)

.PHONY: check-rob-wb bench-rob-wb
check-rob-wb: rv64im
	python3 -B tests/check_rob_wb.py
bench-rob-wb: rv64im
	python3 -B workloads/bench/rob_wb.py --jobs $(BENCH_JOBS)

BENCH_JOBS ?= 3
check-interval: rv64im
	python3 tests/check_interval.py
bench-int-base: rv64im
	python3 -B workloads/bench/run.py --base-only --jobs $(BENCH_JOBS)
bench-int: rv64im
	python3 -B workloads/bench/run.py --jobs $(BENCH_JOBS)

.PHONY: check-commit bench-commit
check-commit: rv64im
	python3 -B tests/check_commit.py
bench-commit: rv64im
	python3 -B workloads/bench/commit.py --jobs $(BENCH_JOBS)
