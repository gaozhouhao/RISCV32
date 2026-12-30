read_liberty $::env(VENDOR)/orfs.lib
foreach shape {32x32 128x32 256x32 512x64 64x64} {
    read_liberty $::env(VENDOR)/ram/fakeram45_$shape.lib
}
read_verilog gates.v
link_design predict_path
create_clock -period 1.000 -name core [get_ports clk]
set_clock_transition 0.05 [get_clocks core]
set inputs [get_ports {redirect restart_*}]
set_input_delay -clock core 0 $inputs
set_input_transition 0.05 $inputs
set_output_delay -clock core 0 [all_outputs]
set_load 5 [all_outputs]
check_setup -verbose
proc report {name type args} {
    report_checks -path_delay $type {*}$args -fields {slew capacitance input_pin net} -digits 5 -no_line_splits > $name.rpt
}
report critical max
report feedback max -from [all_registers -output_pins] -to [get_cells *_ram]
report tagged max -from [get_cells bank*_ram] -to [all_registers -data_pins]
report hold min -from [all_registers -output_pins] -to [all_registers -data_pins]
report_check_types -max_transition -min_period -all_violators -digits 5 > drv.rpt
set pins [get_pins {*_ram/rd_out* *_ram/addr_in* *_ram/ce_in}]
set_clock_uncertainty -setup 0.100 [get_clocks core]
set_load 20 [get_nets -of_objects $pins]
report stress max
report_check_types -max_transition -min_period -all_violators -digits 5 > stress_drv.rpt
exit
