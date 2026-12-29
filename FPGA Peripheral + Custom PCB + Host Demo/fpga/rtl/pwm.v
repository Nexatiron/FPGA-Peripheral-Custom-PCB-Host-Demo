`timescale 1ns/1ps
// -----------------------------------------------------------------------------
// pwm.v - Single PWM channel sharing a global 16-bit period counter
// -----------------------------------------------------------------------------
`default_nettype none

module pwm (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [15:0] counter,
    input  wire [15:0] period,
    input  wire [15:0] duty,
    input  wire        enable,
    output reg         pwm_out
);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            pwm_out <= 1'b0;
        else
            pwm_out <= enable && (period != 16'd0) && (counter < period)
                       && (duty > counter);
    end
endmodule
`default_nettype wire
