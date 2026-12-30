read_liberty $::env(LIBERTY)
read_verilog mapped.v
link_design booth
create_clock -name core -period 1.000 [get_ports clk]
set_clock_transition 0.05 [get_clocks core]
set_input_delay 0.0 -clock core [get_ports {a* b* sa sb}]
set_input_transition 0.05 [get_ports {a* b* sa sb}]
set_output_delay 0.0 -clock core [all_outputs]
set_load 5 [all_outputs]
report_checks -path_delay max -from [all_registers -output_pins] -to [all_registers -data_pins] -fields {capacitance slew input_pin net} -digits 5 -no_line_splits > critical.rpt
report_check_types -max_transition -all_violators -digits 4 > drv.rpt
source stages.tcl
exit
