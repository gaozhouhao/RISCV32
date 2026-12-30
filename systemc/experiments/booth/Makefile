# Independent experiment. No dependency on the CPU RTL or SystemC build.
SHELL := /bin/bash
.DEFAULT_GOAL := report
LIBERTY ?= $(abspath build/NangateOpenCellLibrary_typical.lib)
export LIBERTY
ORFS := https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/master/flow/platforms/nangate45
SHA256 := 8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1
MAIN := k4 k8 k4-4 k8-3 k4-0-8 k8-0-7 k4-0-4-8 k8-0-3-7
SWEEP := k4-0-7 k8-0-6 k4-1-7 k8-1-6 k4-2-7 k8-2-6
CONTROL := r4 r8 r4-0-8 r8-0-7
CASES := $(MAIN) $(SWEEP) $(CONTROL)
STAMPS := $(addprefix build/,$(addsuffix /done,$(CASES)))

$(abspath build/NangateOpenCellLibrary_typical.lib):
	mkdir -p build
	curl -fLsS $(ORFS)/lib/NangateOpenCellLibrary_typical.lib -o $@.part
	echo "$(SHA256)  $@.part" | sha256sum -c -
	mv $@.part $@

build/cells.json: $(LIBERTY)
	mkdir -p build
	yosys -q -p 'read_liberty -ignore_miss_func $(LIBERTY); write_json $@'

build/%/done: build/cells.json generate.py synth.sh prefix.abc analyze.sh check.py timing.tcl Makefile
	PREFIX=$(if $(filter k%,$*),1,0) bash synth.sh $(subst -, ,$(subst r,,$(subst k,,$*)))
	bash analyze.sh $(@D) $(words $(subst -, ,$*))
	touch $@

.PHONY: report iverilog-check
report: $(STAMPS) report.py
	python3 report.py $(CASES)

build/cells.v: $(LIBERTY)
	mkdir -p build
	yosys -q -p 'read_liberty -ignore_miss_func $(LIBERTY); write_verilog -noattr $@'

iverilog-check: build/cells.v build/k4-1-7/done build/k8-0-6/done
	cd build/k4-1-7 && python3 ../../verify.py 3
	cd build/k8-0-6 && python3 ../../verify.py 3

# Adder topology and standard-cell drive comparison. Keep the previously
# measured Booth pipeline cuts fixed and change one topology at a time.
NETWORKS := ks hc bk
BAL_CASES := $(addprefix a64-,$(NETWORKS)) $(addprefix a128-,$(NETWORKS)) \
             $(addprefix m4-,$(NETWORKS)) \
             $(foreach triple,$(NETWORKS),$(addprefix m8-$(triple)-,$(NETWORKS)))

build/dff.csv: balance/dff.tcl balance/measure.py $(LIBERTY)
	mkdir -p build
	python3 balance/measure.py dff

build/bal-%/done: build/cells.json balance/design.py balance/measure.py generate.py synth.sh prefix.abc analyze.sh check.py timing.tcl Makefile
	bash synth.sh balance $*
	bash analyze.sh $(@D) $(if $(filter a%,$*),1,3)
	python3 balance/measure.py $*
	touch $@

.PHONY: balance balance-check
balance: build/dff.csv $(addprefix build/bal-,$(addsuffix /done,$(BAL_CASES))) balance/report.py
	python3 balance/report.py $(BAL_CASES)

balance-check: build/cells.v build/bal-m8-hc-hc/done
	cd build/bal-m8-hc-hc && python3 ../../verify.py 3
