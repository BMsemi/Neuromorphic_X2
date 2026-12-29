// Neuromorphic X2 GEN1 hard macro for synthesis and place and route.
// Define USE_POWER_PINS for the full LEF interface. Use named connections.
// The simulation model provides the same cell when its wrapper is enabled.
`timescale 1ns/1ps
`ifndef NEUROMORPHIC_X2_WB_BEH_AS_RTL
(* blackbox *)
module Neuromorphic_X2_wb (
    // Wishbone classic subordinate
    input         wb_clk_i,
    input         wb_rst_i,
    input         wbs_stb_i,
    input         wbs_cyc_i,
    input         wbs_we_i,
    input  [3:0]  wbs_sel_i,
    input  [31:0] wbs_dat_i,
    input  [31:0] wbs_adr_i,
    output [31:0] wbs_dat_o,
    output        wbs_ack_o,

    // User clock, reset and test interface
    input         user_clk,
    input         user_rst,
    input         ScanInCC,
    input         ScanInDL,
    input         ScanInDR,
    output        ScanOutCC,
    input         TM,

`ifdef USE_POWER_PINS
    inout         VSS,
    inout         VDDA1,
    inout         VDDA2,
    inout         VDDC1,
    inout         VDDC2,
`endif

    // Analog inputs. See the per-pin voltages and sequence in README.md.
    input         Vcc_wl_read,
    input         Vcc_wl_set,
    input         Vcc_wl_reset,
    input         Vcc_set,
    input         Vcc_read,
    input         dc_bias,
    input         Iref,
    input         Vbias,
    input         Vcomp,
    input         Bias_comp2,
    input         VCC_SNEAK
);
endmodule
`endif
