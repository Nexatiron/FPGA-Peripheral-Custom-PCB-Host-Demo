`timescale 1ns/1ps
// -----------------------------------------------------------------------------
// gpio.v - 8 bidirectional GPIO bits using iCE40 SB_IO primitives
//
// Each bit uses PIN_TYPE 6'b1010_01 (combinational tristate, no input register)
// with a constant weak pull-up enabled so unconnected inputs do not float.
// -----------------------------------------------------------------------------
`default_nettype none

module gpio (
    inout  wire [7:0] gpio,
    input  wire [7:0] dir,        // 1 = output, 0 = input
    input  wire [7:0] out,
    output wire [7:0] in
);

    genvar i;
    generate
        for (i = 0; i < 8; i = i + 1) begin : gen_gpio
            wire oe   = dir[i];
            wire dout = out[i];
            wire din;

            SB_IO #(
                .PIN_TYPE(6'b1010_01),
                .PULLUP (1'b1)
            ) sbio (
                .PACKAGE_PIN        (gpio[i]),
                .LATCH_INPUT_VALUE  (1'b0),
                .CLOCK_ENABLE       (1'b1),
                .INPUT_CLK          (1'b0),
                .OUTPUT_CLK         (1'b0),
                .OUTPUT_ENABLE      (oe),
                .D_OUT_0            (dout),
                .D_OUT_1            (1'b0),
                .D_IN_0             (din),
                .D_IN_1             ()
            );
            assign in[i] = din;
        end
    endgenerate
endmodule
`default_nettype wire
