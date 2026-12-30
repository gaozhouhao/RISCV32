# Measure Q at the pin, and setup and hold separately at D.
read_liberty $::env(LIBERTY)
read_verilog cell.v
link_design ff
create_clock -name core -period 1.0 [get_ports clk]
set_clock_transition 0.05 [get_clocks core]
set_input_delay 0.2 -clock core [get_ports d]
set_input_transition 0.05 [get_ports d]
set_output_delay 0.0 -clock core [get_ports q]
report_checks -from [get_ports d] -to [get_pins dut/D] -path_delay max -digits 6 -fields {capacitance slew input_pin net} > setup.rpt
report_checks -from [get_ports d] -to [get_pins dut/D] -path_delay min -digits 6 -fields {capacitance slew input_pin net} > hold.rpt
foreach load {1 2 4 5 6 8 10 12 15 20 25 30 40 50} {
    set_load $load [get_ports q]
    report_checks -from [get_pins dut/Q] -to [get_ports q] -path_delay max -digits 6 -fields {capacitance slew input_pin net} > q$load.rpt
}
exit
