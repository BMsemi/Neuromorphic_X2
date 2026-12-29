// Self-checking SystemVerilog example for the X2 GEN1 Wishbone model.
`timescale 1ns/1ps
module Neuromorphic_X2_wb_tb;
    localparam [31:0] ADDR = 32'h3000_0004;
    localparam [31:0] EMPTY = 32'hA000_0000;
    localparam [1:0] RESET_CELL = 2'b00, READ_CELL = 2'b01,
                     COMPUTE = 2'b10, SET_CELL = 2'b11;

    reg clk = 0, rst = 1, req = 0, we = 0;
    reg [3:0] sel = 0;
    reg [31:0] addr = 0, data_in = 0;
    wire [31:0] data_out;
    wire ack;
    supply0 gnd;
    supply1 vdd;
    integer col;
    bit passed = 0;  // checked by run.do after simulation

    always #50 clk = ~clk;  // 10 MHz

    // Supply and bias values below are digital placeholders only.
    Neuromorphic_X2_wb dut (
        .wb_clk_i(clk), .wb_rst_i(rst), .wbs_cyc_i(req), .wbs_stb_i(req),
        .wbs_we_i(we), .wbs_sel_i(sel), .wbs_adr_i(addr),
        .wbs_dat_i(data_in), .wbs_dat_o(data_out), .wbs_ack_o(ack),
        .user_clk(clk), .user_rst(rst), .ScanInCC(1'b0), .ScanInDL(1'b0),
        .ScanInDR(1'b0), .ScanOutCC(), .TM(1'b0),
        .VSS(gnd), .VDDA1(vdd), .VDDA2(vdd), .VDDC1(vdd), .VDDC2(vdd),
        .Vcc_wl_read(1'b1), .Vcc_wl_set(1'b1), .Vcc_wl_reset(1'b1),
        .Vcc_set(1'b1), .Vcc_read(1'b1), .dc_bias(1'b1), .Iref(1'b1),
        .Vbias(1'b1), .Vcomp(1'b1), .Bias_comp2(1'b1), .VCC_SNEAK(1'b1)
    );

    function automatic [31:0] command(
        input [1:0] mode, input [8:0] row, input [8:0] column,
        input bank, input launch, input [7:0] pwm
    );
        command = {mode, row, column, 1'b0, bank, launch, 1'b0, pwm};
    endfunction

    // Keep the request stable through the rising edge that samples ACK.
    task automatic transfer(input write_en, input [31:0] value,
                            output reg [31:0] sample);
        begin
            @(negedge clk);
            addr = ADDR;
            sel = 4'hF;
            data_in = value;
            we = write_en;
            req = 1;
            do @(posedge clk); while (ack !== 1'b1);
            sample = data_out;
            @(negedge clk);
            req = 0;
            we = 0;
            sel = 0;
        end
    endtask

    task automatic write_word(input [31:0] value);
        reg [31:0] unused;
        transfer(1'b1, value, unused);
    endtask

    task automatic check_empty;
        reg [31:0] word_read;
        begin
            transfer(1'b0, 0, word_read);
            if (word_read !== EMPTY)
                $fatal(1, "Expected an empty FIFO, got %08h", word_read);
        end
    endtask

    task automatic expect_result(input [1:0] mode, input [8:0] column,
                                 input [13:0] count);
        reg [31:0] got, expected;
        begin
            expected = {7'b0, mode, column, count};
            do transfer(1'b0, 0, got); while (got === EMPTY);
            if (got !== expected)
                $fatal(1, "Column %0d expected %08h, got %08h", column, expected, got);
        end
    endtask

    task automatic check_unselected(input [31:0] address, input [3:0] lanes);
        begin
            @(negedge clk);
            addr = address;
            sel = lanes;
            req = 1;
            repeat (4) begin
                @(posedge clk);
                if (ack !== 1'b0)
                    $fatal(1, "Unexpected ACK at %08h with byte mask %h", addr, sel);
            end
            @(negedge clk);
            req = 0;
        end
    endtask

    initial begin
        repeat (10000) @(posedge clk);
        $fatal(1, "Timeout waiting for Wishbone ACK or a result");
    end

    initial begin
        repeat (4) @(negedge clk);
        rst = 0;
        check_unselected(ADDR + 4, 4'hF);
        check_unselected(ADDR, 4'h3);
        check_empty();

        // Example targets give SET midpoint 1280 and RESET midpoint 384.
        write_word(32'h0600_0400);
        write_word(32'h0200_0100);
        write_word({2'd1, 3'd0, 7'd32, 10'd3, 10'd3});
        check_empty();

        // Exercise the upper boundary of both nine-bit addresses.
        write_word(command(SET_CELL, 511, 511, 0, 0, 5));
        expect_result(SET_CELL, 511, 1285);
        write_word(command(READ_CELL, 511, 511, 0, 0, 2));
        expect_result(READ_CELL, 511, 1287);

        // A second row contributes to the same column. Automatic readback
        // includes the PWM of the previous READ (2).
        write_word(command(SET_CELL, 300, 511, 0, 0, 1));
        expect_result(SET_CELL, 511, 1283);
        write_word(command(COMPUTE, 511, 511, 0, 0, 7));
        write_word(command(COMPUTE, 300, 511, 0, 1, 9));
        expect_result(COMPUTE, 511, 16);
        check_empty();

        // Leave a READ response pending. COMPUTE-all must replace it.
        write_word(command(READ_CELL, 511, 511, 0, 0, 0));
        repeat (180) @(posedge clk);
        write_word(command(COMPUTE, 511, 511, 1, 1, 11));
        repeat (8) @(posedge clk);  // allow the launch to flush the old result
        for (col = 480; col <= 511; col = col + 1)
            expect_result(COMPUTE, col[8:0], col == 511 ? 11 : 0);
        check_empty();

        write_word(command(RESET_CELL, 511, 511, 0, 0, 0));
        expect_result(RESET_CELL, 511, 384);
        write_word(command(READ_CELL, 511, 511, 0, 0, 0));
        expect_result(READ_CELL, 511, 384);
        write_word(command(COMPUTE, 511, 511, 0, 1, 7));
        expect_result(COMPUTE, 511, 0);
        check_empty();

        passed = 1;
        $display("PASS X2 Wishbone configuration, SET, READ, COMPUTE, bank readout and RESET");
        $finish;
    end
endmodule
