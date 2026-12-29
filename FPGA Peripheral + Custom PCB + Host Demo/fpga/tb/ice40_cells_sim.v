// Minimal iCE40 primitive simulation models for iverilog testbenches.
// Synthesis uses the real Yosys/nextpnr SB_IO, SB_GB and SB_RGBA_DRV cells.
`timescale 1ns / 1ps
`default_nettype none

module SB_GB (
    input  USER_SIGNAL_TO_GLOBAL_BUFFER,
    output GLOBAL_BUFFER_OUTPUT
);
    assign GLOBAL_BUFFER_OUTPUT = USER_SIGNAL_TO_GLOBAL_BUFFER;
endmodule

module SB_IO #(
    parameter [5:0] PIN_TYPE = 6'b000000,
    parameter [0:0] PULLUP  = 1'b0
) (
    inout  PACKAGE_PIN,
    input  LATCH_INPUT_VALUE,
    input  CLOCK_ENABLE,
    input  INPUT_CLK,
    input  OUTPUT_CLK,
    input  OUTPUT_ENABLE,
    input  D_OUT_0,
    input  D_OUT_1,
    output D_IN_0,
    output D_IN_1
);
    assign PACKAGE_PIN = OUTPUT_ENABLE ? D_OUT_0 : 1'bz;
    assign D_IN_0 = (PACKAGE_PIN === 1'bz) ? (PULLUP ? 1'b1 : 1'bz)
                                           : PACKAGE_PIN;
    assign D_IN_1 = 1'b0;
endmodule

module SB_RGBA_DRV #(
    parameter CURRENT_MODE = "0b0",
    parameter RGB0_CURRENT = "0b000000",
    parameter RGB1_CURRENT = "0b000000",
    parameter RGB2_CURRENT = "0b000000"
) (
    input  CURREN,
    input  RGBLEDEN,
    input  RGB0PWM,
    input  RGB1PWM,
    input  RGB2PWM,
    output RGB0,
    output RGB1,
    output RGB2
);
    assign RGB0 = CURREN && RGBLEDEN && RGB0PWM;
    assign RGB1 = CURREN && RGBLEDEN && RGB1PWM;
    assign RGB2 = CURREN && RGBLEDEN && RGB2PWM;
endmodule
`default_nettype wire
