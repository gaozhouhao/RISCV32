read_liberty $::env(LIBERTY)
read_verilog mapped.v
link_design divider
create_clock -name core -period 1.000 [get_ports clk]
set_clock_transition 0.05 [get_clocks core]
set data_inputs [get_ports {start reset word_op signed_op dividend* divisor*}]
set_input_delay 0.0 -clock core $data_inputs
set_input_transition 0.05 $data_inputs
set_output_delay 0.0 -clock core [all_outputs]
set_load 5 [all_outputs]
report_checks -path_delay max -from [all_registers -output_pins] -to [all_registers -data_pins] -fields {capacitance slew input_pin net} -digits 5 -no_line_splits > critical.rpt
report_checks -path_delay min -from [all_registers -output_pins] -to [all_registers -data_pins] -digits 5 -no_line_splits > hold.rpt
report_checks -path_delay max -digits 5 -no_line_splits > overall.rpt
report_check_types -max_transition -all_violators -digits 4 > drv.rpt
exit
