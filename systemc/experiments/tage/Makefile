.PHONY: all prepare synthesis verify report
all: report
prepare:
	bash prepare.sh
synthesis: prepare
	python3 -B sweep.py
verify: synthesis
	python3 -B verify.py
report: verify
	python3 -B report.py
