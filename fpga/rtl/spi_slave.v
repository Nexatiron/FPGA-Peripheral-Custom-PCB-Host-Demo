`timescale 1ns/1ps
// -----------------------------------------------------------------------------
// spi_slave.v - Synchronous SPI Mode 0 (CPOL=0, CPHA=0) register-file slave
//
// Word framing (MSB first, 3 bytes per 16-bit register access):
//   Byte 0 : [R/W, addr6:0]   (1 = read, 0 = write)
//   Byte 1 : write data[15:8] or dummy (read)
//   Byte 2 : write data[ 7:0] or dummy (read)
//
// While CS# stays low, bytes 1 and 2 repeat and the register address
// auto-increments after every complete 16-bit word (burst mode).  This lets the
// host stream ADC samples with a single CS# assertion.
//
// The SPI pins are sampled synchronously to the 12 MHz system clock.  With
// SCLK <= 1 MHz this provides >= 12x oversampling and avoids a separate SPI
// clock domain.
// -----------------------------------------------------------------------------
`default_nettype none

module spi_slave (
    input  wire        clk,
    input  wire        rst_n,

    input  wire        sclk,
    input  wire        cs_n,
    input  wire        mosi,
    output reg         miso,

    output reg  [6:0]  reg_addr,
    output reg         reg_we,
    output reg  [15:0] reg_wdata,
    output reg         reg_re,
    input  wire [15:0] reg_rdata,

    output reg         transfer_active,
    output reg         frame_error
);

    // ---- Input synchronizers ------------------------------------------------
    reg sclk_s1, sclk_s2;
    reg cs_n_s1, cs_n_s2;
    reg mosi_s1, mosi_s2;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sclk_s1 <= 1'b0; sclk_s2 <= 1'b0;
            cs_n_s1 <= 1'b1; cs_n_s2 <= 1'b1;
            mosi_s1 <= 1'b0; mosi_s2 <= 1'b0;
        end else begin
            sclk_s1 <= sclk;  sclk_s2 <= sclk_s1;
            cs_n_s1 <= cs_n;  cs_n_s2 <= cs_n_s1;
            mosi_s1 <= mosi;  mosi_s2 <= mosi_s1;
        end
    end

    // One-clock-delayed edge pulses (sclk_s1 is the delayed copy, sclk_s2
    // the two-clock-delayed copy).
    wire sclk_rise =  sclk_s1 & ~sclk_s2;
    wire sclk_fall = ~sclk_s1 &  sclk_s2;
    wire cs_fall   =  cs_n_s2 & ~cs_n_s1;   // active low -> asserted
    wire cs_rise   = ~cs_n_s2 &  cs_n_s1;   // deasserted

    // ---- Byte / word state --------------------------------------------------
    reg [2:0]  bit_cnt;      // 0..7 rising edges seen in current byte
    reg [1:0]  phase;        // 0 = command, 1 = high byte, 2 = low byte
    reg [7:0]  rx_shift;
    reg [7:0]  tx_shift;
    reg        is_read;
    reg [7:0]  wr_hi;
    reg        active;
    reg        byte_end;      // 8th rising edge of current byte seen
    reg        addr_inc;      // defer address increment until after reg_we/re

    wire [7:0] rx_byte = {rx_shift[6:0], mosi_s2};

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            bit_cnt         <= 3'd0;
            phase           <= 2'd0;
            rx_shift        <= 8'h00;
            tx_shift        <= 8'h00;
            is_read         <= 1'b0;
            wr_hi           <= 8'h00;
            active          <= 1'b0;
            byte_end        <= 1'b0;
            addr_inc        <= 1'b0;
            reg_addr        <= 7'h00;
            reg_we          <= 1'b0;
            reg_wdata       <= 16'h0000;
            reg_re          <= 1'b0;
            transfer_active <= 1'b0;
            frame_error     <= 1'b0;
            miso            <= 1'b0;
        end else begin
            reg_we      <= 1'b0;
            reg_re      <= 1'b0;
            frame_error <= 1'b0;

            if (addr_inc) begin
                reg_addr <= reg_addr + 1'b1;
                addr_inc <= 1'b0;
            end

            if (cs_fall) begin
                active          <= 1'b1;
                transfer_active <= 1'b1;
                bit_cnt         <= 3'd0;
                phase           <= 2'd0;
                rx_shift        <= 8'h00;
                tx_shift        <= 8'h00;
                byte_end        <= 1'b0;
                addr_inc        <= 1'b0;
                miso            <= 1'b0;
            end

            if (cs_rise) begin
                active          <= 1'b0;
                transfer_active <= 1'b0;
                phase           <= 2'd0;
                bit_cnt         <= 3'd0;
                byte_end        <= 1'b0;
                addr_inc        <= 1'b0;
                if (bit_cnt != 3'd0)
                    frame_error <= 1'b1;   // CS# deasserted mid-byte
            end

            // ---- Master drives on falling edge, slave samples on rising -----
            if (active && sclk_rise) begin
                rx_shift <= rx_byte;
                if (bit_cnt == 3'd7) begin
                    bit_cnt  <= 3'd0;
                    byte_end <= 1'b1;
                    case (phase)
                        2'd0: begin
                            is_read  <= rx_byte[7];
                            reg_addr <= rx_byte[6:0];
                            phase    <= 2'd1;
                        end
                        2'd1: begin
                            if (is_read) begin
                                // MISO of byte 1 is loaded at the byte's last
                                // falling edge, so nothing to latch here.
                            end else begin
                                wr_hi <= rx_byte;
                            end
                            phase <= 2'd2;
                        end
                        2'd2: begin
                            if (is_read) begin
                                reg_re <= 1'b1;         // low byte of read word
                            end else begin
                                reg_we    <= 1'b1;
                                reg_wdata <= {wr_hi, rx_byte};
                            end
                            addr_inc <= 1'b1;           // after reg_we / reg_re
                            phase    <= 2'd1;           // burst: next word
                        end
                        default: phase <= 2'd0;
                    endcase
                end else begin
                    bit_cnt <= bit_cnt + 1'b1;
                end
            end

            // ---- Slave changes MISO on falling edge -------------------------
            if (active && sclk_fall) begin
                if (byte_end) begin
                    // End of byte: preload first bit of the next byte.
                    // reg_addr / reg_rdata are stable by the falling edge.
                    byte_end <= 1'b0;
                    if (is_read && phase == 2'd1) begin
                        tx_shift <= reg_rdata[15:8];
                        miso     <= reg_rdata[15];
                    end else if (is_read && phase == 2'd2) begin
                        tx_shift <= reg_rdata[7:0];
                        miso     <= reg_rdata[7];
                    end else begin
                        tx_shift <= 8'h00;
                        miso     <= 1'b0;
                    end
                end else begin
                    tx_shift <= {tx_shift[6:0], 1'b0};
                    miso     <= tx_shift[6];
                end
            end
        end
    end
endmodule
`default_nettype wire
