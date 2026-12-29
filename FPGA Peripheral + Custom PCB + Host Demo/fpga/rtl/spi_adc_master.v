`timescale 1ns/1ps
// -----------------------------------------------------------------------------
// spi_adc_master.v - MCP3208 12-bit 8-channel SPI ADC controller
//
// Uses the standard 24-bit MCP3208 framing (CPOL=0, CPHA=0):
//   MOSI [23:19] = 5'b00000
//   MOSI [18]    = start bit (1)
//   MOSI [17]    = SGL/DIFF (1 = single-ended, 0 = differential)
//   MOSI [16:14] = channel select (D2 forced to 0 in differential mode)
//   MOSI [13:0]  = don't care (zeros)
//   MISO [11:0]  = 12-bit conversion result (right-aligned)
//
// In differential mode CH0/CH1, CH2/CH3, CH4/CH5 and CH6/CH7 form pairs
// selected by channel[1:0].
// -----------------------------------------------------------------------------
`default_nettype none

module spi_adc_master (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        start,
    input  wire [2:0]  channel,
    input  wire        diff_mode,
    input  wire [3:0]  clk_div,     // SCLK = clk / (2 * (clk_div + 1))

    output reg         cs_n,
    output reg         sclk,
    output reg         mosi,
    input  wire        miso,

    output reg  [11:0] adc_data,
    output reg         adc_valid,   // one-clock pulse
    output reg         busy
);

    localparam [4:0] LAST_BIT = 5'd23;

    reg [3:0]  div_cnt;
    reg [4:0]  bit_idx;
    reg [23:0] tx_word;
    reg [23:0] rx_word;
    reg        running;
    wire       half_tick = (div_cnt == clk_div);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            div_cnt   <= 4'd0;
            bit_idx   <= 5'd0;
            tx_word   <= 24'h000000;
            rx_word   <= 24'h000000;
            cs_n      <= 1'b1;
            sclk      <= 1'b0;
            mosi      <= 1'b0;
            adc_data  <= 12'h000;
            adc_valid <= 1'b0;
            busy      <= 1'b0;
            running   <= 1'b0;
        end else begin
            adc_valid <= 1'b0;

            if (!running) begin
                cs_n <= 1'b1;
                sclk <= 1'b0;
                mosi <= 1'b0;
                if (start) begin
                    tx_word <= {5'b00000,
                                1'b1,                        // start
                                ~diff_mode,                  // SGL/DIFF
                                (diff_mode ? 1'b0 : channel[2]),
                                channel[1:0],
                                14'b0000_0000_0000_00};
                    rx_word <= 24'h000000;
                    bit_idx <= 5'd0;
                    div_cnt <= 4'd0;
                    cs_n    <= 1'b0;
                    sclk    <= 1'b0;
                    mosi    <= tx_word[23];
                    busy    <= 1'b1;
                    running <= 1'b1;
                end
            end else if (half_tick) begin
                div_cnt <= 4'd0;
                if (!sclk) begin
                    // Rising edge: master samples MISO, slave samples MOSI.
                    sclk   <= 1'b1;
                    rx_word <= {rx_word[22:0], miso};
                end else begin
                    // Falling edge: advance MOSI and bit counter.
                    sclk   <= 1'b0;
                    tx_word <= {tx_word[22:0], 1'b0};
                    mosi    <= tx_word[22];
                    if (bit_idx == LAST_BIT) begin
                        adc_data  <= rx_word[11:0];
                        adc_valid <= 1'b1;
                        cs_n      <= 1'b1;
                        busy      <= 1'b0;
                        running   <= 1'b0;
                    end else begin
                        bit_idx <= bit_idx + 1'b1;
                    end
                end
            end else begin
                div_cnt <= div_cnt + 4'd1;
            end
        end
    end
endmodule
`default_nettype wire
