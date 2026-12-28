// -----------------------------------------------------------------------------
// tb_sensor_hub.v - Self-checking testbench for sensor_hub_top
//
// Drives the FT232H-style mode-0 SPI framing and emulates an MCP3208 ADC.
// Run with: iverilog -g2005-sv -o tb.vvp -s tb_sensor_hub rtl/*.v tb/*.v
//            vvp tb.vvp
// -----------------------------------------------------------------------------
`timescale 1ns / 1ps

module tb_sensor_hub;

    parameter SYS_PERIOD = 83.333;   // 12 MHz
    parameter SPI_HALF   = 300;      // 1.67 MHz SCLK (< 1 MHz recommended)

    reg         clk_12m = 1'b0;
    always #(SYS_PERIOD/2) clk_12m = ~clk_12m;

    reg         spi_sck = 1'b0;
    reg         spi_cs_n = 1'b1;
    reg         spi_mosi = 1'b0;
    wire        spi_miso;

    wire        adc_cs_n;
    wire        adc_sclk;
    wire        adc_mosi;
    reg         adc_miso = 1'b0;
    wire        adc_done;

    wire [3:0]  pwm;
    wire [7:0]  gpio;
    reg  [7:0]  gpio_drive = 8'h00;
    reg  [7:0]  gpio_drive_en = 8'h00;
    assign gpio[7:4] = 4'bzzzz;
    assign gpio[3:0] = gpio_drive_en[3:0] ? gpio_drive[3:0] : 4'bzzzz;

    reg         user_btn_n = 1'b1;
    reg         ext_trig = 1'b0;
    wire        rgb0, rgb1, rgb2;

    integer errors = 0;
    integer checks = 0;

    sensor_hub_top dut (
        .clk_12m    (clk_12m),
        .spi_sck    (spi_sck),
        .spi_mosi   (spi_mosi),
        .spi_miso   (spi_miso),
        .spi_cs_n   (spi_cs_n),
        .adc_cs_n   (adc_cs_n),
        .adc_sclk   (adc_sclk),
        .adc_mosi   (adc_mosi),
        .adc_miso   (adc_miso),
        .adc_done   (adc_done),
        .pwm        (pwm),
        .gpio       (gpio),
        .user_btn_n (user_btn_n),
        .ext_trig   (ext_trig),
        .rgb0       (rgb0),
        .rgb1       (rgb1),
        .rgb2       (rgb2)
    );

    // ---- SPI master tasks (mode 0: sample MISO on rising, drive MOSI on fall)-
    task spi_xfer;
        input  [7:0] tx;
        output [7:0] rx;
        integer i;
        begin
            rx = 8'h00;
            for (i = 0; i < 8; i = i + 1) begin
                spi_mosi = tx[7-i];
                #(SPI_HALF/2);
                spi_sck = 1'b1;
                #(SPI_HALF/2);
                rx = {rx[6:0], spi_miso};
                #(SPI_HALF/2);
                spi_sck = 1'b0;
                #(SPI_HALF/2);
            end
        end
    endtask

    task spi_write;
        input [6:0] addr;
        input [15:0] data;
        reg [7:0] dummy;
        begin
            #(100);
            spi_cs_n = 1'b0;
            #(SPI_HALF/2);
            spi_xfer({1'b0, addr}, dummy);
            spi_xfer(data[15:8], dummy);
            spi_xfer(data[7:0],  dummy);
            #(SPI_HALF/2);
            spi_cs_n = 1'b1;
            #(200);
        end
    endtask

    task spi_read;
        input  [6:0] addr;
        output [15:0] data;
        reg [7:0] b0, b1, b2;
        begin
            #(100);
            spi_cs_n = 1'b0;
            #(SPI_HALF/2);
            spi_xfer({1'b1, addr}, b0);
            spi_xfer(8'h00, b1);
            spi_xfer(8'h00, b2);
            #(SPI_HALF/2);
            spi_cs_n = 1'b1;
            data = {b1, b2};
            #(200);
        end
    endtask

    task check_eq;
        input [63:0] got;
        input [63:0] exp;
        input [255:0] msg;
        begin
            checks = checks + 1;
            if (got !== exp) begin
                $display("FAIL: %0s : got 0x%0h, expected 0x%0h @ %0t",
                         msg, got, exp, $time);
                errors = errors + 1;
            end
        end
    endtask

    // ---- MCP3208 behavioural model -----------------------------------------
    // Captures the 5-bit command header on the first 10 rising SCLK edges and
    // returns a distinct 12-bit result for each channel on the last 12 edges.
    reg [4:0]  adc_hdr = 5'b00000;
    reg [4:0]  adc_bit_cnt = 5'd0;
    reg [11:0] adc_sample = 12'h400;

    always @(posedge adc_sclk) begin
        if (adc_cs_n) begin
            adc_bit_cnt <= 5'd0;
            adc_hdr     <= 5'b00000;
        end else begin
            adc_hdr     <= {adc_hdr[3:0], adc_mosi};
            adc_bit_cnt <= adc_bit_cnt + 5'd1;
            // At the 11th rising edge the start/SGL/D2/D1/D0 header is complete.
            if (adc_bit_cnt == 5'd10)
                adc_sample <= 12'h400 + (adc_hdr[2:0] * 12'h111);
        end
    end

    // Master falling edge: shift MISO out (12 result bits on edges 13..24)
    always @(negedge adc_sclk) begin
        if (adc_cs_n || adc_bit_cnt < 5'd12 || adc_bit_cnt > 5'd23)
            adc_miso <= 1'b0;
        else
            adc_miso <= adc_sample[23 - adc_bit_cnt];
    end
    always @(negedge adc_cs_n) begin
        adc_miso    <= 1'b0;
        adc_bit_cnt <= 5'd0;
        adc_hdr     <= 5'b00000;
    end

    // ---- Main stimulus ------------------------------------------------------
    reg [15:0] rd, status, expected;
    reg [7:0]  b;
    integer    i, k;

    initial begin
        $display("=== sensor_hub_top testbench ===");
        repeat (300) @(posedge clk_12m);   // allow power-on reset to finish

        // 1. ID and default registers
        spi_read(7'h00, rd);
        check_eq(rd, 16'h1C40, "ID register");
        spi_read(7'h08, rd);
        check_eq(rd, 16'd2400, "default PWM period");
        spi_read(7'h04, rd);
        check_eq(rd, 16'd7, "default ADC clock divider");

        // 2. GPIO direction / output / input
        spi_write(7'h05, 16'h00F0);          // GPIO[7:4] outputs, [3:0] inputs
        spi_write(7'h06, 16'h00A0);          // drive 1010 on GPIO[7:4]
        gpio_drive    = 8'h0C;               // external inputs on GPIO[3:0]
        gpio_drive_en = 8'h0F;
        repeat (5) @(posedge clk_12m);
        spi_read(7'h07, rd);
        check_eq(rd, 16'h00AC, "GPIO_IN reads driven outputs and external pins");
        spi_read(7'h06, rd);
        check_eq(rd, 16'h00A0, "GPIO_OUT reads back driven value");
        spi_read(7'h05, rd);
        check_eq(rd, 16'h00F0, "GPIO_DIR reads back");

        // 3. PWM output duty cycle
        spi_write(7'h08, 16'd100);           // period = 100 clocks
        spi_write(7'h09, 16'd25);            // PWM0 duty = 25/100
        spi_write(7'h02, 16'h0004);          // PWM_EN = 1
        repeat (150) @(posedge clk_12m);
        begin : pwm_check
            integer high_cnt;
            high_cnt = 0;
            for (k = 0; k < 100; k = k + 1) begin
                @(posedge clk_12m);
                #(1);
                if (pwm[0]) high_cnt = high_cnt + 1;
            end
            if (high_cnt < 22 || high_cnt > 28) begin
                $display("FAIL: PWM0 duty high_cnt=%0d, expected ~25", high_cnt);
                errors = errors + 1;
            end
            checks = checks + 1;
        end
        check_eq(pwm[3], 1'b0, "PWM3 idle at duty 0");

        // 4. Read-only register write protection
        spi_write(7'h00, 16'hDEAD);
        spi_read(7'h01, status);
        check_eq(status[6], 1'b1, "write-protect error latched in STATUS[6]");
        spi_read(7'h00, rd);
        check_eq(rd, 16'h1C40, "ID unchanged after write attempt");
        spi_read(7'h01, status);
        check_eq(status[6], 1'b0, "write-protect error cleared on STATUS read");

        // 5. ADC one-shot conversion on CH3
        spi_write(7'h03, 16'h0003);          // ADC_CFG: single-ended CH3
        spi_write(7'h04, 16'd1);             // fast ADC SCLK for sim (3 MHz sim)
        spi_write(7'h02, 16'h0001);          // ADC_START pulse
        repeat (300) @(posedge clk_12m);
        spi_read(7'h0F, rd);                 // ADC_LAST
        expected = 12'h400 + (12'd3 * 12'h111);
        check_eq(rd[11:0], expected[11:0], "ADC_LAST = CH3 sample");
        check_eq(rd[12], 1'b1, "ADC_LAST valid bit");
        spi_read(7'h01, status);
        check_eq(status[11:7], 5'd1, "ADC FIFO count = 1");

        // 6. ADC burst: 4 conversions on CH0..CH3 then FIFO pop
        spi_write(7'h02, 16'h0010);          // FIFO_CLR pulse
        spi_read(7'h01, status);
        check_eq(status[11:7], 5'd0, "FIFO cleared");
        for (k = 0; k < 4; k = k + 1) begin
            spi_write(7'h03, 16'h0000 + k);
            spi_write(7'h02, 16'h0001);
            repeat (300) @(posedge clk_12m);
        end
        spi_read(7'h01, status);
        check_eq(status[11:7], 5'd4, "4 samples in FIFO");
        for (k = 0; k < 4; k = k + 1) begin
            spi_read(7'h10, rd);             // ADC_FIFO pop
            expected = 12'h400 + (k * 12'h111);
            check_eq(rd[11:0], expected[11:0], "ADC FIFO sample order");
        end
        spi_read(7'h10, rd);
        check_eq(rd[15], 1'b1, "ADC FIFO underflow flag on empty read");

        // 7. SPI burst auto-increment read
        spi_write(7'h05, 16'h0034);          // GPIO_DIR  = 0x34
        spi_write(7'h06, 16'h0078);          // GPIO_OUT  = 0x78
        begin
            reg [7:0] b_hi0, b_lo0, b_hi1, b_lo1;
            #(100);
            spi_cs_n = 1'b0;
            #(SPI_HALF/2);
            spi_xfer(8'h85, b);
            spi_xfer(8'h00, b_hi0);
            spi_xfer(8'h00, b_lo0);
            spi_xfer(8'h00, b_hi1);
            spi_xfer(8'h00, b_lo1);
            #(SPI_HALF/2);
            spi_cs_n = 1'b1;
            check_eq({b_hi0, b_lo0}, 16'h0034, "burst word 0 = GPIO_DIR");
            check_eq({b_hi1, b_lo1}, 16'h0078, "burst word 1 = GPIO_OUT");
        end

        // 8. RGB LED manual override
        spi_write(7'h02, 16'h0020);          // RGB_OVERRIDE = 1
        spi_write(7'h0D, 16'h00F7);          // current code 0xF, RGB0+1+2 on
        repeat (5) @(posedge clk_12m);
        check_eq({rgb0, rgb1, rgb2}, 3'b111, "RGB manual override on");

        // 9. External button and trigger inputs
        user_btn_n = 1'b0;
        repeat (5) @(posedge clk_12m);
        spi_read(7'h01, status);
        check_eq(status[1], 1'b1, "USER_BTN active-low input");
        user_btn_n = 1'b1;

        // 10. Frame error (CS# deasserted mid-byte)
        #(100);
        spi_cs_n = 1'b0;
        #(SPI_HALF/2);
        spi_xfer(8'h00, b);
        for (i = 0; i < 3; i = i + 1) begin  // 3 bits of a partial byte
            spi_mosi = 1'b0;
            #(SPI_HALF/2);
            spi_sck = 1'b1;
            #(SPI_HALF);
            spi_sck = 1'b0;
            #(SPI_HALF/2);
        end
        #(100);
        spi_cs_n = 1'b1;
        #(200);
        spi_read(7'h01, status);
        check_eq(status[5], 1'b1, "SPI frame error detected");
        spi_read(7'h01, status);
        check_eq(status[5], 1'b0, "SPI frame error cleared on STATUS read");

        $display("=== %0d checks, %0d errors ===", checks, errors);
        if (errors == 0)
            $display("TESTBENCH PASSED");
        else
            $display("TESTBENCH FAILED");
        $finish;
    end

    initial begin
        #2000000;
        $display("FAIL: testbench timeout");
        $finish;
    end
endmodule
