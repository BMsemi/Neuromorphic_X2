<table>
  <tr>
    <td align="center"><img src="bm-lab-logo-white.jpg" alt="BM LABS" width="200"/></td>
    <td align="center"><img src="chip_foundry_logo.png" alt="ChipFoundry" width="200"/></td>
  </tr>
</table>

# Neuromorphic X2 – Analog In-Memory Compute IP Macro

Neuromorphic X2 is a **512 × 512 ReRAM hard macro** for SKY130. A 32-bit Wishbone
host can program individual cells, read them back and issue compute operations
across selected rows and columns.

[Run the Wishbone example](hdl/beh_model/README.md#run-the-example) ·
[View the pin reference](doc/Pin%20Description.pdf) ·
[Open the interface diagram](doc/symbol.jpg)

## Key features

- A 512 × 512 1T1R tiles provides 262,144 cells.
- One memory-mapped register handles configuration, commands, status and results.
- The digital model implements SET, RESET, READ and COMPUTE, with separate
  32-word command and result FIFOs.

## Summary

| Property | X2 GEN1 |
|---|---|
| Hard macro | `Neuromorphic_X2_wb` |
| Footprint | 3,900 × 3,750 µm, origin (0, 0) |
| Wishbone | Classic 32-bit transfers at `0x3000_0004` |
| Clock and reset | 10 MHz, active-high reset for at least 300 ns |
| Metadata | [Neuromorphic_X2.yaml](Neuromorphic_X2.yaml) |

## Process to write to ReRAM

![X2 Wishbone command and result flow through the two FIFOs and the 512 × 512 array](doc/Process_to_write_to_ReRAM_CIM.png)

### Wishbone access and startup

1. Hold `wb_rst_i` high with the clock running and requests idle for at least
   three full cycles. Release reset before the first transfer.
2. Write the [three configuration words](hdl/beh_model/README.md#configuration)
   to `0x3000_0004` with `wbs_sel_i = 4'hF`.
3. Send a SET or RESET command with a 9-bit row, a 9-bit column and an 8-bit PWM.
   Write ACK means that the FIFO accepted the command. Programming finishes later.
4. Read the same register for the automatic readback. In the model, an empty
   FIFO returns `0xA000_0000`. Drain pending results before launching COMPUTE
   because each launch clears unread results.

### Wishbone command word

Rows and columns each use all nine address bits.

| Bits | Field |
|---|---|
| `[31:30]` | Operation mode |
| `[29:21]` | Global row, 0–511 |
| `[20:12]` | Global column, 0–511 |
| `[11:8]` | Operation controls |
| `[7:0]` | Data / PWM value |

## Physical integration

Use the [Verilog stub](hdl/NEUROMORPHIC_X2_stub.v) for synthesis and place
and route. Define `USE_POWER_PINS` for the full 129-pin interface and use named
connections. Keep the three GEN1 views together.

| View | Use |
|---|---|
| [LEF](lef/Neuromorphic_X2_wb.lef) | Place the macro, connect its pins and respect the routing obstructions |
| [GDS](gds/Neuromorphic_X2_wb.gds) | Check the integration boundary and pin geometry. The supplied black box omits internal wiring |
| [Liberty](lib/Neuromorphic_X2_wb.lib) | Load the timing model for `Neuromorphic_X2_wb` |

The GDS boundary is on layer `235/4`. Route to the LEF pin layers, including
`Vcomp` on met3 and `VCC_SNEAK` on met4. Confirm the final layout and electrical
limits with the IP provider before tapeout.

## Clock, reset and bias connections

Drive `wb_clk_i` at 10 MHz (100 ns period). The digital model ignores `user_clk`
and `user_rst`. Confirm their physical connections and reset-release timing
with the IP provider. **Drive `VCC_SNEAK` externally at 2.00 V. Do not leave it
floating.** Use these GEN1 requirements where older guides differ.

> [!WARNING]
> **Confirm `VDDA1` compatibility before power-up.** The Double-Wide wrapper
> connects `VDDA1` directly to ChipFoundry’s `vdda` rail. The [original GEN1 pin table](https://github.com/BMsemi/Neuromorphic_X2/blob/ef0584ed14407d0f6971defa0ff5fd92004d1a8a/README.md#clock-reset-and-bias-connections)
> lists 3.00 V. The 3.30 V design target applies only to `VDDA1` and still needs
> electrical qualification.

| Supply or input | Voltage | Connection |
|---|---:|---|
| `VSS` | 0.00 V | Ground reference |
| `VDDA1` | 3.30 V (Double-Wide target) | Analog supply via `vdda`. GEN1 reference 3.00 V. See warning above. |
| `VDDA2`, `VDDC1`, `VDDC2` | 1.80 V | Supplies |
| `VCC_SNEAK` | 2.00 V | Analog input |
| `Vcc_read` | 0.30 V | Analog input |
| `Vcc_set` | 3.30 V | Analog input |
| `Vcc_wl_read` | 0.70 V | Analog input |
| `Vcc_wl_set` | 1.80 V | Analog input |
| `Vcc_wl_reset` | 2.60 V | Analog input |
| `dc_bias` | 1.50 V | Analog input |
| `Iref` | 1.00 V | Analog input |
| `Vbias` | 1.60 V | Analog input |
| `Vcomp` | 0.90 V | Analog input |
| `Bias_comp2` | 0.60 V | Analog input |

**Power-up sequence.** Connect `VSS`, then bring up `VDDA1`, `VDDA2`,
`VDDC1` and `VDDC2`. Some documents call `VDDC2` by the alias `VCCD2`.
Use `VDDC2` in the netlist. Apply the analog inputs in table order, from
`VCC_SNEAK` through `Bias_comp2`.

The [±50 mV test tolerance](https://github.com/BMsemi/Neuromorphic_X2/blob/ea622b18e625fe5242545a6c2a885a2c442ce04e/README.md#L208-L218) uses the GEN1 nominal voltages relative to `VSS`.
It does not establish operating limits or qualify the 3.30 V target.
Confirm absolute maximum and off-state limits, per-pin currents,
ramp and settling times, power-down order, split-supply operation, retention
and interrupted programming separately with the IP provider.

## Simulation

The [behavioral model](hdl/beh_model/Neuromorphic_X2_wb_beh.v) and
[self-checking testbench](hdl/beh_model/Neuromorphic_X2_wb_tb.v) use
SystemVerilog. See the [simulation guide](hdl/beh_model/README.md) for
Icarus Verilog and Questa/ModelSim instructions, register fields and results.
The [measurement data](doc/ReRAM_array_multibit_measured_data.pdf) is separate
from the model's digital checks.
