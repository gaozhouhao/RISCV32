# Nangate45 uses ns. ASAP7 uses ps. Keep physical targets identical.
if {[info exists ::env(ASAP7_LIBS)]} {
    foreach lib $::env(ASAP7_LIBS) {read_liberty $lib}
    set period 1000.0
} else {
    read_liberty $::env(LIBERTY)
    set period 1.0
}
set slew [expr {$period * 0.05}]
read_verilog gates.v
link_design wb
create_clock -name core -period $period [get_ports clk]
set_clock_transition $slew [get_clocks core]
set ins [get_ports {a b op alu_* old_* allocate issue issue_* meta retire reset status_only}]
set_input_delay -clock core 0 $ins
set_input_transition $slew $ins
set_output_delay -clock core 0 [all_outputs]
set_load 5 [all_outputs]
check_setup -verbose
proc path {name from to {sense max}} {
    report_checks -path_delay $sense -from $from -to $to -fields {capacitance slew input_pin net} -digits 5 -no_line_splits > $name.rpt
}
set launch [all_registers -output_pins]
set capture [all_registers -data_pins]
set operands [get_pins {ff_a_q_*/Q* ff_b_q_*/Q* ff_op_q_*/Q*}]
set result [get_pins ff_result_q_*/D]
if {[string match "split-*" $::env(CASE)]} {
    set operands [get_pins {ff_a_q_*/Q* ff_b_q_*/Q* ff_op_q_*/Q* ff_sub_q_*/Q*}]
}
path critical $launch $capture
path hold $launch $capture min
path write $launch $result
path status $launch [get_pins {ff_done_*/D ff_grant_*/D ff_retry_0/D ff_collision_*/D}]
path read $launch [get_pins {ff_head_meta_*/D ff_head_result_*/D}]
path older [get_pins {ff_old_valid_q_*/Q* ff_old_tag_q_*/Q* ff_old_data_q_*/Q*}] $result
if {$::env(CASE) == "split-2"} {
    path alu $launch [get_pins ff_cut_*/D]
    path second [get_pins ff_cut_*/Q*] $result
} elseif {$::env(STAGES) == 2} {
    path alu $operands [get_pins ff_pipe_data_q_*/D]
    path second [get_pins ff_pipe_data_q_*/Q*] $result
} else {
    path alu $operands $result
}
report_check_types -max_transition -min_period -all_violators -digits 5 > drv.rpt
set_clock_uncertainty -setup [expr {$period * 0.1}] [get_clocks core]
path stress $launch $capture
exit
