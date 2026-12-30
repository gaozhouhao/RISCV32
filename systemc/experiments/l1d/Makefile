.PHONY: all prepare synthesis verify cacti report
export LIBERTY := $(CURDIR)/build/vendor/orfs.lib
CACTI := build/vendor/cacti-1ffd8dfb10303d306ecd8d215320aea07651e878

all: report cacti

prepare:
	bash prepare.sh

synthesis: prepare
	python3 launch.py
	cd build && yosys -Q -p 'read_liberty -ignore_miss_func $(LIBERTY); write_verilog -noattr cells.v' > cells.log

verify: synthesis
	python3 verify.py

report: verify
	python3 report.py

cacti: prepare
	$(MAKE) -C $(CACTI)
	python3 cacti_sweep.py
