<table>
  <tr>
    <td align="center"><img src="bm-lab-logo-white.jpg" alt="BM LABS Logo" width="200"/></td>
    <td align="center"><img src="chip_foundry_logo.png" alt="ChipFoundry Logo" width="200"/></td>
  </tr>
</table>

# Neuromorphic X2

Neuromorphic X2 is a 512×512 ReRAM compute-in-memory macro with a 32-bit
Wishbone interface. The array is arranged as 16×16 tiles of 32×32 cells.
The Wishbone behavioral model supports SET, RESET, READ and COMPUTE, with
32-word command and result FIFOs.

## Repository

| Path | Contents |
|---|---|
| [hdl/beh_model/](hdl/beh_model/) | Wishbone behavioral model and Word integration guide |
| [FPGA/](FPGA/) | Synthesizable digital implementation, tests and reports; see the [FPGA guide](FPGA/README.md) |
| [gds/](gds/), [lef/](lef/), [lib/](lib/) | Layout, physical abstract and Liberty view |
| [doc/](doc/) | [Pin reference](doc/Pin%20Description.pdf), [interface diagram](doc/symbol.jpg), and measurement data |
| [Neuromorphic_X2.yaml](Neuromorphic_X2.yaml) | IP metadata and register address |

The protocol below describes `hdl/beh_model/Neuromorphic_X2_wb_beh.v`.
The FPGA implementation has its own interface and execution flow.

## Physical integration

Use the GEN1 GDS and LEF together. The footprint is **3900 × 3750 µm**
with origin `(0, 0)` and a full-outline `prBoundary` on GDS layer `235/4`.
The LEF defines 129 pins, including the met3 `Vcomp` and met4 `VCC_SNEAK`
landings. Update the floorplan and route against the new LEF when replacing
an older view. Confirm connectivity and electrical limits with the final
signoff views.

## Clock, reset and bias connections

- `wb_clk_i`: 10 MHz, 100 ns period.
- `wb_rst_i`: active high; assert for at least three complete clock cycles
  (300 ns) with the clock running. Keep Wishbone requests inactive during reset.
- `VCC_SNEAK`: external 2.0 V analog input. It must not be left floating.

These values supersede older values or omissions in the bundled guides.

| Pin | Direction | Nominal |
|---|---|---:|
| `VSS` | INOUT | 0.00 V |
| `VDDA1` | INOUT | 3.00 V |
| `VDDA2` | INOUT | 1.80 V |
| `VDDC1` | INOUT | 1.80 V |
| `VDDC2` / `VCCD2` alias | INOUT | 1.80 V |
| `VCC_SNEAK` | INPUT | 2.00 V |
| `Vcc_read` | INPUT | 0.30 V |
| `Vcc_set` | INPUT | 3.30 V |
| `Vcc_wl_read` | INPUT | 0.70 V |
| `Vcc_wl_set` | INPUT | 1.80 V |
| `Vcc_wl_reset` | INPUT | 2.60 V |
| `dc_bias` | INPUT | 1.50 V |
| `Iref` | INPUT | 1.00 V |
| `Vbias` | INPUT | 1.60 V |
| `Vcomp` | INPUT | 0.90 V |
| `Bias_comp2` | INPUT | 0.60 V |

The stated ±50 mV tolerance is relative to the listed nominal; `VSS` is the
ground reference. This does not specify absolute-maximum or off-state limits.

For power-up, connect `VSS` and bring up `VDDA1`, `VDDA2`, `VDDC1` and
`VDDC2`/`VCCD2` first. Then apply `VCC_SNEAK`, `Vcc_read`, `Vcc_set`,
`Vcc_wl_read`, `Vcc_wl_set`, `Vcc_wl_reset`, `dc_bias`, `Iref`, `Vbias`,
`Vcomp`, and `Bias_comp2` in that order.

Per-pin currents, ramp/settling times, power-down sequencing, split-supply
operation, retention and interrupted-programming limits require separate
silicon/CF confirmation.
Physical `user_clk`/`user_rst` ties and reset-release timing also require
confirmation; the digital wrapper ignores these two pins.

## Wishbone access and startup

The default register address is `0x3000_0004`, configurable through
`ADDR_MATCH`. Use full-word accesses with `wbs_sel_i = 4'b1111`.

Set `wbs_we_i` for writes and clear it for reads. Assert `wbs_cyc_i` and
`wbs_stb_i`, hold the request stable until `wbs_ack_o`, then release both
before the next transfer. Sample read data on ACK. An incorrect address or
partial byte select receives no ACK.

Write ACK confirms entry into the command FIFO. Commands execute sequentially;
a full command FIFO delays ACK. Normal reads pop one result or return
`0xA000_0000` when empty. COMPUTE launch can briefly delay bus access while
the result FIFO is cleared.

Model reset clears the array, configuration, FIFOs and pending operations.
The first three accepted writes after reset are configuration words; they
produce no results.

| Write | Bits | Field |
|---:|---|---|
| 0 | `[15:0]` | `target_set1` |
| 0 | `[31:16]` | `target_set2` |
| 1 | `[15:0]` | `target_reset1` |
| 1 | `[31:16]` | `target_reset2` |
| 2 | `[9:0]` | `no_of_clk_cycles` |
| 2 | `[19:10]` | `counter_value` |
| 2 | `[26:20]` | `tdc_time_out` |
| 2 | `[29:27]` | Reserved |
| 2 | `[31:30]` | `tdc_dead_time` |

After configuration, the model initializes cell levels to the RESET target
midpoint. Reconfiguration requires another reset.

## Command format

| Bits | Field |
|---|---|
| `[31:30]` | Mode: `00` RESET, `01` READ, `10` COMPUTE, `11` SET |
| `[29:21]` | Global row, 0–511 |
| `[20:12]` | Global column, 0–511 |
| `[11]` | Return status on subsequent reads instead of FIFO data |
| `[10]` | COMPUTE-all: select the addressed 32-column bank |
| `[9]` | Launch COMPUTE |
| `[8]` | Reserved; write zero |
| `[7:0]` | PWM value |

SET and RESET program one cell and append one readback result. In the model,
they set or clear the cell's digital state and update its 14-bit level using
the corresponding target midpoint plus PWM. Automatic readback uses the PWM
from the most recent READ, initially zero. READ returns the selected cell level
plus its command PWM, subject to the count limit below.

### COMPUTE

A COMPUTE burst accepts 1–32 packets. Each packet selects a row and its PWM;
repeating a row replaces its PWM. The operation launches when bit 9 is set or
the executor processes packet 32. A non-COMPUTE command cancels an incomplete
burst.

Normal COMPUTE returns one result per unique selected column, in ascending
order. Its modeled count is:

```text
count[column] = sum(PWM[row] for selected rows with cell_state[row][column] = 1)
```

With bit 10 set, the column address selects a bank:

```text
bank_base = (column / 32) * 32       // integer division
result columns = bank_base ... bank_base + 31
```

For example, column 68 selects columns 64–95. If several packets set bit 10,
the last such packet selects the bank. Once enabled, COMPUTE-all overrides
individual column selections for that burst.

Each launch discards all unread results, including SET/RESET/READ responses.
For example, if 22 old words remain, the next COMPUTE-all replaces them with
32 new results. Accumulating packets before launch does not clear the FIFO.
SET, RESET and READ append results and wait when the FIFO is full; because
execution is sequential, a queued COMPUTE cannot bypass a stalled operation.

To read all 512 columns for the selected input rows, perform 16 COMPUTE-all
operations and drain each bank's 32 results before launching the next. Reload
the input packets for each operation. A burst selects at most 32 distinct rows;
a dense computation over all 512 rows requires additional row groups and
accumulation outside this behavioral model.

## Result format

| Bits | Field |
|---|---|
| `[31:25]` | Reserved; zero for normal results |
| `[24:23]` | Operation mode |
| `[22:14]` | Global result column |
| `[13:8]` | Coarse count / upper count bits |
| `[7:0]` | Lower count bits |

The behavioral result `[13:0]` is an unsigned count. The current arithmetic
does not perform the adjacent-column subtraction mentioned in older interface
comments. Software must not sign-extend an independent-column count.

Returned counts are clamped to `{tdc_time_out[5:0], 8'hFF}`.
The empty sentinel `0xA000_0000` is not result data.

When command bit 11 is set, reads return `{29'b0, status_code}` without
popping the FIFO. A subsequent command with bit 11 clear restores result reads.

| Status | Meaning |
|---|---|
| `000` | OK |
| `001` | READ timeout / reserved failure |
| `011` | SET failure |
| `100` | COMPUTE timeout |
| `101` | RESET failure |

The deterministic model normally reports OK; analog failure behavior is not
simulated.

## Coarse-count calibration

The supplied calibration applies only to column 31 at PWM `0xFF`.
For unsigned `C = result[13:8]`, the conductance difference in µS is:

```text
G31_minus_G30 = -211.8666 + 11.9662 * C
G30_minus_G31 =  211.8666 - 11.9662 * C
```

| Supplied raw word | C | Measured G30−G31 (µS) | Predicted G30−G31 (µS) |
|---|---:|---:|---:|
| `0x0007C846` | 8 | +129.8129 | +116.1370 |
| `0x0007D019` | 16 | +14.6274 | +20.4074 |
| `0x0007D243` | 18 | +3.0937 | −3.5250 |
| `0x0007D210` | 18 | −4.8827 | −3.5250 |

These supplied characterization words have mode bits `00` (RESET in the WB
format); they are not COMPUTE transaction goldens. The near-zero example shows
a sign difference between measurement and prediction. Negative values refer
to the conductance difference, not absolute device conductance.

Accept `1 <= C <= 50`. Reject `C=0` as invalid and `C>=51` as over-range;
do not clip it to 50. Reject nonzero reserved bits and exclude the empty
sentinel before decoding. Other columns or PWM settings are uncalibrated by
this dataset. A population 0–32 lookup and sharing a curve across a bank have
not been established by these examples.

## Simulation

Compile `Neuromorphic_X2_wb_beh.v` as SystemVerilog. Use
`Neuromorphic_X2_wb_beh` for functional simulation. Define
`NEUROMORPHIC_X2_WB_BEH_AS_RTL` to enable the `Neuromorphic_X2_wb` wrapper
with the physical pin interface, including `input wire VCC_SNEAK`.

| Parameter | Default |
|---|---:|
| `ADDR_MATCH` | `32'h3000_0004` |
| `READ_DELAY` | 160 clocks |
| `PROGRAM_DELAY` | 360 clocks, plus `no_of_clk_cycles` |
| `COMPUTE_DELAY` | 450 clocks |
| `CONFIG_WRITES` | 3 |
| `INITIAL_CELL_LEVEL` | `14'h0E23` |

The model is non-synthesizable. Delays are simulation parameters, not measured
silicon timing. Analog pins are wire placeholders; they do not simulate
voltage, current or retention. Reset during programming cancels the operation
and resets the modeled array; partial physical programming is not modeled.

The last external regression passed 12 functional cases and six FIFO
replacement/reset cases. The wrapper also passed a 10 MHz clock / 300 ns reset
check. These WB testbenches are not included here; tests under `FPGA/` cover
the separate FPGA implementation.
