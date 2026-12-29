# In the ModelSim or Questa console, run "do run.do" from hdl/beh_model.
if {[batch_mode]} {
    onerror {quit -force -code 1}
}
if {![file isdirectory work]} {
    vlib work
}
vmap work work
vlog -sv +define+NEUROMORPHIC_X2_WB_BEH_AS_RTL Neuromorphic_X2_wb_beh.v Neuromorphic_X2_wb_tb.v
vsim -voptargs=+acc -onfinish stop work.Neuromorphic_X2_wb_tb
if {![batch_mode]} {
    add wave -group Wishbone sim:/Neuromorphic_X2_wb_tb/dut/wb*
    add wave -group Executor sim:/Neuromorphic_X2_wb_tb/dut/wb_behavior_i/config_count
    add wave -group Executor sim:/Neuromorphic_X2_wb_tb/dut/wb_behavior_i/functional_mode
    add wave -group Executor sim:/Neuromorphic_X2_wb_tb/dut/wb_behavior_i/response_empty
}
run -all
if {[batch_mode]} {
    if {[examine -radix unsigned sim:/Neuromorphic_X2_wb_tb/passed] != 1} {
        quit -force -code 1
    }
    quit -force -code 0
}
