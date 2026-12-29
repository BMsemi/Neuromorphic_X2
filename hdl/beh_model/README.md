# Neuromorphic X2 Wishbone behavioral model

The X2 model lets a Wishbone host exercise a 512 × 512 array with separate
32-word command and result FIFOs. The example uses the physical macro's port
names so you can reuse the bus connections in an integration test.

## Run the example

Start in the repository root. Choose one simulator.

### Icarus Verilog

```sh
cd hdl/beh_model
iverilog -g2012 -DNEUROMORPHIC_X2_WB_BEH_AS_RTL -s Neuromorphic_X2_wb_tb -o x2_wb.vvp Neuromorphic_X2_wb_beh.v Neuromorphic_X2_wb_tb.v
vvp x2_wb.vvp
```

### Questa or ModelSim

```sh
cd hdl/beh_model
vsim -c -do run.do
```

For interactive waveforms, open the simulator in `hdl/beh_model` and enter
`do run.do` in the Transcript window. The [script](run.do) groups the Wishbone
signals and command executor state.

### Expected result

```text
PASS X2 Wishbone configuration, SET, READ, COMPUTE, bank readout and RESET
```

The [testbench](Neuromorphic_X2_wb_tb.v) uses a 10 MHz clock and four full
reset cycles. It checks that an invalid address and partial byte select receive
no ACK. It then configures the model and checks full response words, including
the mode and column. It stops on a mismatch or a 10,000-cycle timeout.

| Example in the testbench | Expected count or behavior |
|---|---|
| SET row 511, column 511 with PWM 5 | 1,285 from the SET midpoint of 1,280 plus 5 |
| READ that cell with PWM 2 | 1,287 |
| SET row 300, column 511 with PWM 1 | 1,283 including the previous READ PWM of 2 |
| COMPUTE using the two programmed rows with weights 7 and 9 | One result for column 511 with count 16 |
| COMPUTE-all for row 511 with PWM 11 | Replaces a pending readback. Columns 480–510 return 0, then 511 returns 11 |
| RESET row 511, column 511 with PWM 0 | Both automatic readback and a zero-PWM READ return 384. A subsequent COMPUTE on that cell returns 0 |

These values illustrate the digital model. The testbench uses logic levels as
placeholders for supply and analog inputs. Follow the
[physical pin and bias requirements](../../README.md#clock-reset-and-bias-connections)
for hardware.

## Choose the module

| Purpose | Source and selection |
|---|---|
| Functional simulation of the macro interface | Compile [Neuromorphic_X2_wb_beh.v](Neuromorphic_X2_wb_beh.v) as SystemVerilog with `NEUROMORPHIC_X2_WB_BEH_AS_RTL` defined. Instantiate `Neuromorphic_X2_wb` |
| Direct model access | Compile the same file without the define and instantiate `Neuromorphic_X2_wb_beh` to access the decoder signals |
| Synthesis or physical integration | Use [NEUROMORPHIC_X2_stub.v](../NEUROMORPHIC_X2_stub.v) alone. Set `USE_POWER_PINS` to expose the five supply pins |

The simulation wrapper ignores `user_clk`, `user_rst`, analog inputs and
physical scan inputs. It drives `ScanOutCC` low. It cannot verify analog
current, programming accuracy, retention, scan chains or silicon timing.
For further background see the [behavioral model guide](X2_512x512_Wishbone_Behavioral_Model_Guide.docx).

## Wishbone transfers

Use the default register `0x3000_0004` with `wbs_sel_i = 4'hF`. For a write,
set `wbs_we_i` and present the data. For a read, clear `wbs_we_i`. Assert
`wbs_cyc_i` and `wbs_stb_i` together. Hold the request stable until ACK, sample
read data on the ACK edge and release both signals before the next transfer.
Add a timeout in the host. A wrong address or partial word gets no ACK.

A write completes on entry to the command FIFO. A full FIFO delays ACK. A
normal register read pops a result, or returns `0xA000_0000` if empty. Retry
an empty read later. COMPUTE launch can delay access briefly during the flush.

## Configuration

Keep requests idle during the active-high `wb_rst_i` pulse for at least three
complete 100 ns cycles. Reset clears the modeled array, configuration, FIFOs
and pending work. The first three accepted writes configure the model and
produce no results. The test uses the following example words.

| Order | Example word | Fields |
|---|---|---|
| 1 | `0x0600_0400` | `[15:0] target_set1`, `[31:16] target_set2` |
| 2 | `0x0200_0100` | `[15:0] target_reset1`, `[31:16] target_reset2` |
| 3 | `0x4200_0C03` | `[9:0] no_of_clk_cycles`, `[19:10] counter_value`, `[26:20] tdc_time_out`, `[29:27]` reserved, `[31:30] tdc_dead_time` |

The third word initializes all cell levels to the RESET midpoint. Reconfigure
by resetting the model and sending a new triplet. A model reset during
programming cancels the operation.

## Command format

| Bits | Field |
|---|---|
| `[31:30]` | `00` RESET, `01` READ, `10` COMPUTE, `11` SET |
| `[29:21]` | Global row, 0–511 |
| `[20:12]` | Global column, 0–511 |
| `[11]` | Select status for subsequent bus reads |
| `[10]` | Return all 32 columns in the selected bank for COMPUTE |
| `[9]` | Launch COMPUTE |
| `[8]` | Reserved, write zero |
| `[7:0]` | PWM value |

SET and RESET update the selected bit and store the low 14 bits of the
corresponding target midpoint plus PWM. Each also appends one automatic
readback using the last READ PWM (initially zero). READ appends the selected
cell level plus its own PWM. The result count limit applies to all three.

### COMPUTE

Send one to 32 COMPUTE packets. Each packet supplies a row and its PWM weight.
Repeating a row replaces that weight. Bit 9 or the 32nd packet launches the
operation. Any other mode cancels an incomplete burst.

The model sums the selected row weights where the programmed bit in that
column is 1. It returns one result per unique selected column in ascending
order. Setting bit 10 selects the 32-column bank that contains the specified
column. For example, column 68 selects 64–95. The last packet with bit 10
set determines the bank and overrides individual column selections.

**Drain results before the next launch.** Launch clears the response FIFO,
including any pending SET, RESET or READ results. A partial burst leaves
the FIFO intact. When the FIFO is full, SET, RESET and READ stall until the
host drains a result. A queued COMPUTE cannot bypass a stalled command.

To cover all 512 columns for a set of rows, reload the packets for each of
16 banks, launch COMPUTE-all and drain all 32 words per bank. For more than
32 distinct rows, split the input into groups and accumulate the partial
results in the host.

## Result format

| Bits | Meaning |
|---|---|
| `[31:25]` | Zero for normal results |
| `[24:23]` | Operation mode |
| `[22:14]` | Global column |
| `[13:8]` | Coarse count |
| `[7:0]` | Fine count |

Check for the empty word `0xA000_0000` first. The model returns an unsigned
14-bit count, clamped to `{tdc_time_out[5:0], 8'hFF}`. Its arithmetic treats
each column independently. Do not sign-extend the count or assume the
adjacent-column subtraction described in older comments.

When bit 11 of the active command is set, bus reads return
`{29'b0, status_code}` without popping data. Clear bit 11 on a subsequent
command to restore normal reads. The deterministic model normally reports
OK. Analog failure cases are outside its scope.

| Code | Meaning |
|---|---|
| `000` | OK |
| `001` | READ timeout or reserved failure |
| `011` | SET failure |
| `100` | COMPUTE timeout |
| `101` | RESET failure |

## Simulation parameters

| Parameter | Default |
|---|---|
| `ADDR_MATCH` | `32'h3000_0004` |
| `READ_DELAY` | 160 clocks |
| `PROGRAM_DELAY` | 360 clocks plus `no_of_clk_cycles` |
| `COMPUTE_DELAY` | 450 clocks |
| `CONFIG_WRITES` | 3 |
| `INITIAL_CELL_LEVEL` | `14'h0E23` before configuration |

The waits in the example assume the default delays and three startup words.

## Coarse-count calibration

The supplied calibration applies only to column 31 at PWM `0xFF`.
Use the following equations for the conductance difference in µS, with unsigned `C = result[13:8]`.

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
format). Use them only for calibration. The near-zero example shows
a sign difference between measurement and prediction. A negative value indicates which column has the lower conductance.

Accept `1 <= C <= 50`. Reject `C=0` as invalid and `C>=51` as over-range.
Do not clip it to 50. Reject nonzero reserved bits and exclude the empty
sentinel before decoding. Other columns or PWM settings are uncalibrated by
this dataset. A population 0–32 lookup and sharing a curve across a bank have
not been established by these examples.
