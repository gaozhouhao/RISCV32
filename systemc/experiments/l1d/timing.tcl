read_liberty $::env(LIBERTY)
foreach shape {32x32 64x25 128x32 256x32 512x64} {read_liberty ../vendor/ram/fakeram45_$shape.lib}
read_verilog timed.v
link_design l1hit
create_clock -name core -period 1.000 [get_ports clk]
set_clock_transition 0.05 [get_clocks core]
set src [get_ports {valid op* addr* f3* wdata* install_way*}]
set_input_delay -max 0.0 -clock core $src
set_input_delay -min 0.0 -clock core $src
set_input_transition 0.05 $src
set_output_delay 0.0 -clock core [all_outputs]
set_load 5 [all_outputs]
check_setup -verbose
proc timing {name args} {
    report_checks -path_delay max {*}$args -fields {capacitance slew input_pin net} -digits 5 -no_line_splits > $name.rpt
}
set s1 [get_cells {mid_ff_* *data_ram *dirty_ram}]
set s2 [get_cells out_ff_*]
timing critical
timing s1 -to $s1
timing s2 -to $s2
timing inputs -from [get_cells launch_*]
timing from_tag -from [get_cells *tag_ram]
timing from_data -from [get_cells *data_ram]
timing to_data -to [get_cells *data_ram]
report_checks -path_delay min -from [all_registers -output_pins] -to [concat $s1 $s2 [get_cells {pre_ff_* *tag_ram}]] -digits 5 -no_line_splits > hold.rpt
report_checks -path_delay min -from [get_cells launch_*] -digits 5 -no_line_splits > input_hold.rpt
report_check_types -max_transition -min_period -all_violators -digits 4 > drv.rpt
# Set wire capacitance per unique macro signal net. No clock load or
# path derating in the baseline. This is an explicit stress test only.
set macro_pins [get_pins {*_ram/rd_out* *_ram/addr_in* *_ram/wd_in* *_ram/w_mask_in* *_ram/ce_in *_ram/we_in}]
set macro_nets [get_nets -of_objects $macro_pins]
puts "Macro signal nets [llength $macro_nets]"
set_clock_uncertainty -setup 0.100 [get_clocks core]
foreach cap {10 20} {
    set_load $cap $macro_nets
    timing stress${cap}_s1 -to $s1
    timing stress${cap}_s2 -to $s2
    timing stress${cap}_inputs -from [get_cells launch_*]
    report_check_types -max_transition -all_violators -digits 4 > stress${cap}_drv.rpt
}
exit
