# Standalone comparison. Share the pinned Nangate45 library and ABC recipe.
SHELL := /bin/bash
.DEFAULT_GOAL := report
NANGATE := $(abspath ../booth/build/NangateOpenCellLibrary_typical.lib)
LIBERTY ?= $(NANGATE)
export LIBERTY

SHAPES := r2 s4 r4 r8 r16
CASES := $(foreach shape,$(SHAPES),$(addprefix $(shape)-,fixed-hc skip-hc)) \
         r4-fixed-ks r4-skip-ks r8-fixed-ks r8-skip-ks
INPUTS := emit_divider.py divider.v.in synth.sh timing.tcl Makefile \
          ../booth/prefix.abc ../booth/generate.py ../booth/balance/design.py

$(NANGATE):
	$(MAKE) -C ../booth "$@"

build/cells.json: $(LIBERTY)
	mkdir -p build
	yosys -q -p 'read_liberty -ignore_miss_func $(LIBERTY); write_json $@'

build/cells.v: $(LIBERTY)
	mkdir -p build
	yosys -q -p 'read_liberty -ignore_miss_func $(LIBERTY); write_verilog -noattr $@'

.PRECIOUS: build/%/mapped.ok
build/%/mapped.ok: $(INPUTS) $(LIBERTY)
	bash synth.sh $*
	touch $@

build/%/check.json: build/%/mapped.ok build/cells.json verify.py vectors.py ../booth/check.py
	cd $(@D) && yosys -q -p 'read_verilog mapped.v; write_json parsed.json' && python3 ../../verify.py

.PHONY: report iverilog-check
report: timing-check view.html.in $(addprefix build/,$(addsuffix /check.json,$(CASES))) report.py
	python3 report.py $(CASES)

iverilog-check: build/cells.v build/r4-skip-hc/mapped.ok build/r8-skip-hc/mapped.ok
	cd build/r4-skip-hc && python3 ../../icarus.py
	cd build/r8-skip-hc && python3 ../../icarus.py

build/timing_test: timing_test.cpp muldiv_timing.hpp
	mkdir -p build
	$(CXX) -std=c++17 -O2 -Wall -Wextra -Wpedantic $< -o $@

.PHONY: timing-check
timing-check: build/timing_test
	set -o pipefail; python3 vectors.py | build/timing_test
