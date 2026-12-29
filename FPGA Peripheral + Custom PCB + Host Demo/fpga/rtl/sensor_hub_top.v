`timescale 1ns/1ps
// -----------------------------------------------------------------------------
// sensor_hub_top.v - iCE40UP5K register-mapped GPIO / PWM / SPI-ADC peripheral
//
// Connected to an FT232H MPSSE SPI master (mode 0) on the custom carrier PCB.
// Runs from a 12 MHz external crystal; all timings are derived from this clock.
//
// See ../docs/register_map.md for the full register map and SPI framing.
// -----------------------------------------------------------------------------
`default_nettype none

module sensor_hub_top (
    input  wire        clk_12m,

    // FT232H MPSSE SPI (ADBUS0..3)
    input  wire        spi_sck,
    input  wire        spi_mosi,
    output wire        spi_miso,
    input  wire        spi_cs_n,

    // MCP3208 SPI ADC
    output wire        adc_cs_n,
    output wire        adc_sclk,
    output wire        adc_mosi,
    input  wire        adc_miso,
    output wire        adc_done,

    // PWM and GPIO expansion headers
    output wire [3:0]  pwm,
    inout  wire [7:0]  gpio,

    // Front panel / trigger
    input  wire        user_btn_n,
    input  wire        ext_trig,

    // iCE40 UltraPlus RGB open-drain LEDs (LEDs wired from +3V3 to pin)
    output wire        rgb0,
    output wire        rgb1,
    output wire        rgb2
);

    // ---- Global clock buffer and power-on reset -----------------------------
    wire clk;
    SB_GB clk_gb (
        .USER_SIGNAL_TO_GLOBAL_BUFFER (clk_12m),
        .GLOBAL_BUFFER_OUTPUT         (clk)
    );

    // ~21 us power-on reset at 12 MHz so all state machines start defined
    // without requiring an external reset pin.
    reg [7:0] por_cnt = 8'd0;
    wire por_n = (por_cnt == 8'hFF);
    always @(posedge clk)
        if (!por_n) por_cnt <= por_cnt + 8'd1;

    // ---- Register addresses ------------------------------------------------
    localparam [6:0] REG_ID           = 7'h00;
    localparam [6:0] REG_STATUS       = 7'h01;
    localparam [6:0] REG_CONTROL      = 7'h02;
    localparam [6:0] REG_ADC_CFG      = 7'h03;
    localparam [6:0] REG_ADC_DIV      = 7'h04;
    localparam [6:0] REG_GPIO_DIR     = 7'h05;
    localparam [6:0] REG_GPIO_OUT     = 7'h06;
    localparam [6:0] REG_GPIO_IN      = 7'h07;
    localparam [6:0] REG_PWM_PERIOD   = 7'h08;
    localparam [6:0] REG_PWM_DC0      = 7'h09;
    localparam [6:0] REG_PWM_DC1      = 7'h0A;
    localparam [6:0] REG_PWM_DC2      = 7'h0B;
    localparam [6:0] REG_PWM_DC3      = 7'h0C;
    localparam [6:0] REG_LED_CTRL     = 7'h0D;
    localparam [6:0] REG_ADC_INTERVAL = 7'h0E;
    localparam [6:0] REG_ADC_LAST     = 7'h0F;
    localparam [6:0] REG_ADC_FIFO     = 7'h10;

    // ---- SPI slave signals -------------------------------------------------
    wire [6:0]  reg_addr;
    wire        reg_we;
    wire [15:0] reg_wdata;
    wire        reg_re;
    reg  [15:0] reg_rdata;
    wire        frame_error;

    // ---- Control / status registers ----------------------------------------
    reg         ctl_adc_start;    // self-clearing
    reg         ctl_adc_auto;
    reg         ctl_pwm_en;
    reg         ctl_heartbeat_en;
    reg         ctl_fifo_clr;     // self-clearing
    reg         ctl_rgb_override;
    reg  [2:0]  adc_channel;
    reg         adc_diff;
    reg  [3:0]  adc_div;
    reg  [7:0]  gpio_dir;
    reg  [7:0]  gpio_out;
    wire [7:0]  gpio_in;
    reg  [15:0] pwm_period;
    reg  [15:0] pwm_dc [0:3];
    reg  [15:0] led_ctrl;
    reg  [15:0] adc_interval;
    reg         status_adc_valid_flag;
    reg         status_wp_err;
    wire        ro_reg = (reg_addr == REG_ID)     || (reg_addr == REG_STATUS) ||
                         (reg_addr == REG_GPIO_IN)|| (reg_addr == REG_ADC_LAST) ||
                         (reg_addr == REG_ADC_FIFO);

    wire [4:0]  fifo_count;
    wire        fifo_full;
    wire        fifo_empty;
    wire [11:0] fifo_latest;
    wire        adc_valid;
    wire        adc_busy;

    reg         heartbeat;
    reg  [21:0] hb_counter;
    reg  [16:0] adc_act_counter;
    reg         adc_activity;
    reg         user_btn;
    reg         ext_trig_s;

    // Input synchronizers for buttons / trigger
    reg btn_s1, btn_s2, trig_s1, trig_s2;
    always @(posedge clk) begin
        if (!por_n) begin
            btn_s1 <= 1'b1; btn_s2 <= 1'b1;
            trig_s1 <= 1'b0; trig_s2 <= 1'b0;
            user_btn <= 1'b0; ext_trig_s <= 1'b0;
        end else begin
            btn_s1  <= user_btn_n;
            btn_s2  <= btn_s1;
            trig_s1 <= ext_trig;
            trig_s2 <= trig_s1;
            user_btn   <= ~btn_s2;
            ext_trig_s <= trig_s2;
        end
    end

    // Heartbeat divider (toggles every 2^22 clocks ~= 0.35 s at 12 MHz)
    always @(posedge clk) begin
        if (!por_n) begin
            hb_counter <= 22'd0;
            heartbeat  <= 1'b0;
        end else begin
            hb_counter <= hb_counter + 22'd1;
            if (&hb_counter)
                heartbeat <= ~heartbeat;
        end
    end

    // External trigger pulses ADC_START when rising
    reg trig_prev;
    always @(posedge clk)
        if (!por_n) trig_prev <= 1'b0;
        else        trig_prev <= ext_trig_s;
    wire trig_pulse = ext_trig_s & ~trig_prev;

    // ---- ADC FIFO (16 x 12-bit) --------------------------------------------
    reg [11:0] fifo_mem [0:15];
    reg [4:0]  fifo_wr_ptr;
    reg [4:0]  fifo_rd_ptr;
    reg [4:0]  fifo_count_r;

    assign fifo_count = fifo_count_r;
    assign fifo_full  = (fifo_count_r == 5'd16);
    assign fifo_empty = (fifo_count_r == 5'd0);

    wire fifo_pop = reg_re && (reg_addr == REG_ADC_FIFO);
    wire fifo_push;
    // Accept a sample that arrives on the same cycle a read frees a slot.
    wire do_pop  = fifo_pop && !fifo_empty;
    wire do_push = fifo_push && (!fifo_full || do_pop);

    always @(posedge clk) begin
        if (!por_n || ctl_fifo_clr) begin
            fifo_wr_ptr  <= 5'd0;
            fifo_rd_ptr  <= 5'd0;
            fifo_count_r <= 5'd0;
        end else begin
            // A push and a pop in the same cycle must both commit. Two
            // separate nonblocking assignments to fifo_count_r would leave
            // only the pop, dropping the new sample's count.
            if (do_push) begin
                fifo_mem[fifo_wr_ptr[3:0]] <= fifo_latest;
                fifo_wr_ptr <= fifo_wr_ptr + 5'd1;
            end
            if (do_pop)
                fifo_rd_ptr <= fifo_rd_ptr + 5'd1;
            case ({do_push, do_pop})
                2'b10: fifo_count_r <= fifo_count_r + 5'd1;
                2'b01: fifo_count_r <= fifo_count_r - 5'd1;
                default: ;
            endcase
        end
    end

    wire [11:0] fifo_rdata = fifo_mem[fifo_rd_ptr[3:0]];

    // ---- ADC controller ----------------------------------------------------
    wire        adc_start_pulse;
    reg  [15:0] auto_delay;

    assign adc_start_pulse = ctl_adc_start || trig_pulse;
    assign fifo_push       = adc_valid;
    assign adc_done        = adc_activity;

    // Auto-conversion timer: reload after each finished conversion, fire only
    // when the FIFO has room so samples are never dropped.
    always @(posedge clk) begin
        if (!por_n || !ctl_adc_auto || ctl_fifo_clr) begin
            auto_delay <= adc_interval;
        end else if (adc_busy) begin
            auto_delay <= adc_interval;
        end else if (auto_delay == 16'd0) begin
            auto_delay <= adc_interval;
        end else begin
            auto_delay <= auto_delay - 16'd1;
        end
    end

    wire auto_start = ctl_adc_auto && !adc_busy && !fifo_full
                      && (auto_delay == 16'd0);

    spi_adc_master u_adc (
        .clk       (clk),
        .rst_n     (por_n),
        .start     (adc_start_pulse || auto_start),
        .channel   (adc_channel),
        .diff_mode (adc_diff),
        .clk_div   (adc_div),
        .cs_n      (adc_cs_n),
        .sclk      (adc_sclk),
        .mosi      (adc_mosi),
        .miso      (adc_miso),
        .adc_data  (fifo_latest),
        .adc_valid (adc_valid),
        .busy      (adc_busy)
    );

    // Sticky "conversion complete" flag and LED activity stretch
    always @(posedge clk) begin
        if (!por_n) begin
            status_adc_valid_flag <= 1'b0;
            adc_activity          <= 1'b0;
            adc_act_counter       <= 17'd0;
        end else if (adc_valid) begin
            status_adc_valid_flag <= 1'b1;
            adc_activity          <= 1'b1;
            adc_act_counter       <= 17'd119999;   // ~10 ms at 12 MHz
        end else begin
            if ((reg_re && reg_addr == REG_STATUS) ||
                (reg_we && reg_wdata[4] && reg_addr == REG_CONTROL))
                status_adc_valid_flag <= 1'b0;
            if (adc_act_counter != 17'd0) begin
                adc_act_counter <= adc_act_counter - 17'd1;
            end else begin
                adc_activity <= 1'b0;
            end
        end
    end

    // ---- PWM ---------------------------------------------------------------
    reg [15:0] pwm_counter;
    wire [3:0] pwm_raw;
    wire pwm_counter_tick = (pwm_period != 16'd0) &&
                            (pwm_counter >= pwm_period - 16'd1);

    always @(posedge clk) begin
        if (!por_n || pwm_counter_tick)
            pwm_counter <= 16'd0;
        else
            pwm_counter <= pwm_counter + 16'd1;
    end

    genvar ch;
    generate
        for (ch = 0; ch < 4; ch = ch + 1) begin : gen_pwm
            pwm u_pwm (
                .clk     (clk),
                .rst_n   (por_n),
                .counter (pwm_counter),
                .period  (pwm_period),
                .duty    (pwm_dc[ch]),
                .enable  (ctl_pwm_en),
                .pwm_out (pwm_raw[ch])
            );
        end
    endgenerate
    assign pwm = pwm_raw;

    // ---- GPIO --------------------------------------------------------------
    gpio u_gpio (
        .gpio (gpio),
        .dir  (gpio_dir),
        .out  (gpio_out),
        .in   (gpio_in)
    );

    // ---- SPI register bus --------------------------------------------------
    spi_slave u_spi (
        .clk             (clk),
        .rst_n           (por_n),
        .sclk            (spi_sck),
        .cs_n            (spi_cs_n),
        .mosi            (spi_mosi),
        .miso            (spi_miso),
        .reg_addr        (reg_addr),
        .reg_we          (reg_we),
        .reg_wdata       (reg_wdata),
        .reg_re          (reg_re),
        .reg_rdata       (reg_rdata),
        .transfer_active (),
        .frame_error     (frame_error)
    );

    // Sticky frame error, cleared on STATUS read
    reg frame_error_latch;
    always @(posedge clk) begin
        if (!por_n)
            frame_error_latch <= 1'b0;
        else if (frame_error)
            frame_error_latch <= 1'b1;
        else if (reg_re && reg_addr == REG_STATUS)
            frame_error_latch <= 1'b0;
    end

    // Sticky write-protect error, cleared on STATUS read
    always @(posedge clk) begin
        if (!por_n)
            status_wp_err <= 1'b0;
        else if (reg_we && ro_reg)
            status_wp_err <= 1'b1;
        else if (reg_re && reg_addr == REG_STATUS)
            status_wp_err <= 1'b0;
    end

    // ---- Combinational register read ---------------------------------------
    always @(*) begin
        // Default: last sample / status
        reg_rdata = 16'h0000;
        case (reg_addr)
            REG_ID:           reg_rdata = 16'h1C40;
            REG_STATUS:       reg_rdata = {3'b001, 1'b0, fifo_count,
                                           status_wp_err, frame_error_latch,
                                           status_adc_valid_flag, adc_busy,
                                           ext_trig_s, user_btn,
                                           ctl_heartbeat_en & heartbeat};
            REG_CONTROL:      reg_rdata = {10'b0, ctl_rgb_override,
                                           ctl_heartbeat_en, ctl_pwm_en,
                                           ctl_adc_auto, ctl_adc_start};
            REG_ADC_CFG:      reg_rdata = {12'b0, adc_diff, adc_channel};
            REG_ADC_DIV:      reg_rdata = {12'b0, adc_div};
            REG_GPIO_DIR:     reg_rdata = {8'h00, gpio_dir};
            REG_GPIO_OUT:     reg_rdata = {8'h00, gpio_out};
            REG_GPIO_IN:      reg_rdata = {8'h00, gpio_in};
            REG_PWM_PERIOD:   reg_rdata = pwm_period;
            REG_PWM_DC0:      reg_rdata = pwm_dc[0];
            REG_PWM_DC1:      reg_rdata = pwm_dc[1];
            REG_PWM_DC2:      reg_rdata = pwm_dc[2];
            REG_PWM_DC3:      reg_rdata = pwm_dc[3];
            REG_LED_CTRL:     reg_rdata = led_ctrl;
            REG_ADC_INTERVAL: reg_rdata = adc_interval;
            REG_ADC_LAST:     reg_rdata = {3'b000, status_adc_valid_flag,
                                           fifo_latest};
            // Empty reads are exactly 0x8000 (underflow, sample forced to 0).
            REG_ADC_FIFO:     reg_rdata = fifo_empty ? 16'h8000
                                      : {1'b0, 3'b000, fifo_rdata};
            default:          reg_rdata = 16'h0000;
        endcase
    end

    // ---- Register writes ---------------------------------------------------
    integer i;
    always @(posedge clk) begin
        if (!por_n) begin
            ctl_adc_start    <= 1'b0;
            ctl_adc_auto     <= 1'b0;
            ctl_pwm_en       <= 1'b0;
            ctl_heartbeat_en <= 1'b1;
            ctl_fifo_clr     <= 1'b0;
            ctl_rgb_override <= 1'b0;
            adc_channel      <= 3'd0;
            adc_diff         <= 1'b0;
            adc_div          <= 4'd7;       // 750 kHz ADC SCLK
            gpio_dir         <= 8'h00;
            gpio_out         <= 8'h00;
            pwm_period       <= 16'd2400;   // 5 kHz PWM
            led_ctrl         <= 16'h0000;
            adc_interval     <= 16'd11999;  // ~1 ms auto-conversion period
            for (i = 0; i < 4; i = i + 1)
                pwm_dc[i] <= 16'd0;
        end else begin
        ctl_adc_start <= 1'b0;
        ctl_fifo_clr  <= 1'b0;

        if (reg_we && !ro_reg) begin
            case (reg_addr)
                REG_CONTROL: begin
                    ctl_adc_start     <= reg_wdata[0];
                    ctl_adc_auto      <= reg_wdata[1];
                    ctl_pwm_en        <= reg_wdata[2];
                    ctl_heartbeat_en  <= reg_wdata[3];
                    ctl_fifo_clr      <= reg_wdata[4];
                    ctl_rgb_override  <= reg_wdata[5];
                end
                REG_ADC_CFG: begin
                    adc_channel <= reg_wdata[2:0];
                    adc_diff    <= reg_wdata[3];
                end
                REG_ADC_DIV:      adc_div      <= reg_wdata[3:0];
                REG_GPIO_DIR:     gpio_dir     <= reg_wdata[7:0];
                REG_GPIO_OUT:     gpio_out     <= reg_wdata[7:0];
                REG_PWM_PERIOD:   pwm_period   <= reg_wdata;
                REG_PWM_DC0:      pwm_dc[0]    <= reg_wdata;
                REG_PWM_DC1:      pwm_dc[1]    <= reg_wdata;
                REG_PWM_DC2:      pwm_dc[2]    <= reg_wdata;
                REG_PWM_DC3:      pwm_dc[3]    <= reg_wdata;
                REG_LED_CTRL:     led_ctrl     <= reg_wdata;
                REG_ADC_INTERVAL: adc_interval <= reg_wdata;
                default: ;
            endcase
        end
        end
    end

    // ---- RGB LEDs via SB_RGBA_DRV ------------------------------------------
    // SB_RGBA_DRV current is a synthesis parameter, not a runtime port.
    // LED_CTRL[7:4] is stored and readable, but does not change drive current.
    wire [2:0] rgb_auto_pwm = {pwm_raw[0], adc_activity,
                               ctl_heartbeat_en ? heartbeat : 1'b0};
    wire [2:0] rgb_manual_pwm = led_ctrl[2:0];

    SB_RGBA_DRV #(
        .CURRENT_MODE ("0b0"),
        .RGB0_CURRENT ("0b000011"),
        .RGB1_CURRENT ("0b000011"),
        .RGB2_CURRENT ("0b000011")
    ) u_rgb (
        .CURREN   (1'b1),
        .RGBLEDEN (1'b1),
        .RGB0PWM  (ctl_rgb_override ? rgb_manual_pwm[0] : rgb_auto_pwm[0]),
        .RGB1PWM  (ctl_rgb_override ? rgb_manual_pwm[1] : rgb_auto_pwm[1]),
        .RGB2PWM  (ctl_rgb_override ? rgb_manual_pwm[2] : rgb_auto_pwm[2]),
        .RGB0     (rgb0),
        .RGB1     (rgb1),
        .RGB2     (rgb2)
    );

endmodule
`default_nettype wire
