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

build/rv32sc: $(SOURCES) $(HEADERS) Makefile
	mkdir -p build
	$(CXX) -std=c++17 $(CXXFLAGS) -Wall -Wextra -Wpedantic $(SOURCES) $(SC_FLAGS) -o $@

build/npc/Vcpu: ARCH = NPC
build/cache/Vcpu: ARCH = YSYXSOC
build/npc/Vcpu build/cache/Vcpu: $(RTL) $(V)/params.vh $(SOURCES) rtl.cpp $(HEADERS) Makefile
	mkdir -p $(@D)
	verilator $(VFLAGS) -DARCH_$(ARCH) --Mdir $(@D) $(RTL) \
	  --exe $(abspath $(SOURCES) rtl.cpp) --build -j 2 \
	  -CFLAGS "-std=c++17 -DLOCKSTEP -DREF_$(ARCH) $(filter -I%,$(SC_FLAGS))" \
	  -LDFLAGS "$(filter-out -I%,$(SC_FLAGS))"

lockstep: build/npc/Vcpu build/cache/Vcpu
check: all lockstep
	bash tests/check.sh

.PHONY: regression
regression: check
	bash tests/regression.sh
