#!/usr/bin/env python3
# -----------------------------------------------------------------------------
# design_spec.py - Single source of truth for the FPGA peripheral / KiCad PCB
#                  / host demo starter kit.
#
# Every generator (KiCad schematic, pcbnew board, PCF constraints, pinout docs,
# BOM, netlist) imports this module so RTL, PCB and host software cannot drift
# apart.  All coordinates are in millimetres, KiCad's native unit.
# -----------------------------------------------------------------------------
"""Single-source hardware specification for the iCE40UP5K + FT232H sensor hub."""

from __future__ import annotations

SPEC_VERSION = "1.1"
BOARD_NAME = "sensor_hub"
PROJECT_TITLE = "iCE40UP5K + FT232H SPI Sensor Hub"
BOARD_WIDTH = 90.0
BOARD_HEIGHT = 65.0
BOARD_THICKNESS = 1.6
COPPER_LAYERS = 2

# Board design rules (2-layer, standard low-cost fab)
MIN_TRACK_WIDTH = 0.20
MIN_CLEARANCE = 0.15
MIN_VIA_DIAMETER = 0.60
MIN_VIA_DRILL = 0.30
DEFAULT_SIGNAL_WIDTH = 0.25
DEFAULT_POWER_WIDTH = 0.50
DEFAULT_ANALOG_WIDTH = 0.30

# -----------------------------------------------------------------------------
# Register map (matches fpga/rtl/sensor_hub_top.v)
# -----------------------------------------------------------------------------
REGISTERS = [
    (0x00, "ID",           "RO", 0x1C40, "Silicon/board ID constant"),
    (0x01, "STATUS",       "RO", 0x0088, "[15:13]=001, [11:7]=FIFO_COUNT, [6]=WP_ERR, [5]=FRAME_ERR, [4]=ADC_VALID, [3]=ADC_BUSY, [2]=EXT_TRIG, [1]=USER_BTN, [0]=HEARTBEAT; read clears WP_ERR/FRAME_ERR"),
    (0x02, "CONTROL",      "RW", 0x0008, "[0]=ADC_START pulse, [1]=ADC_AUTO, [2]=PWM_EN, [3]=HEARTBEAT_EN, [4]=FIFO_CLR pulse, [5]=RGB_OVERRIDE"),
    (0x03, "ADC_CFG",      "RW", 0x0000, "[2:0]=CHANNEL, [3]=DIFF_MODE"),
    (0x04, "ADC_DIV",      "RW", 0x0007, "[3:0]=ADC SCLK divider; SCLK = 12 MHz / (2*(div+1))"),
    (0x05, "GPIO_DIR",     "RW", 0x0000, "[7:0]=direction, 1=output"),
    (0x06, "GPIO_OUT",     "RW", 0x0000, "[7:0]=output drive value"),
    (0x07, "GPIO_IN",      "RO", 0x0000, "[7:0]=pin state (inputs have pull-ups)"),
    (0x08, "PWM_PERIOD",   "RW", 0x0960, "PWM period in 12 MHz clock cycles (2400 = 5 kHz)"),
    (0x09, "PWM_DC0",      "RW", 0x0000, "PWM channel 0 high-time in clock cycles"),
    (0x0A, "PWM_DC1",      "RW", 0x0000, "PWM channel 1 high-time in clock cycles"),
    (0x0B, "PWM_DC2",      "RW", 0x0000, "PWM channel 2 high-time in clock cycles"),
    (0x0C, "PWM_DC3",      "RW", 0x0000, "PWM channel 3 high-time in clock cycles"),
    (0x0D, "LED_CTRL",     "RW", 0x0000, "[7:4]=SB_RGBA_DRV current code, [2:0]=manual RGB PWM"),
    (0x0E, "ADC_INTERVAL", "RW", 0x2EE7, "Auto-conversion period in clock cycles (11999 = ~1 ms)"),
    (0x0F, "ADC_LAST",     "RO", 0x0000, "[12]=VALID sticky, [11:0]=latest 12-bit conversion result"),
    (0x10, "ADC_FIFO",     "RO", 0x0000, "Pop-on-read: [15]=UNDERFLOW, [11:0]=sample"),
]

# -----------------------------------------------------------------------------
# FPGA pin map: (physical pin, PCF pin name, net, notes)
# -----------------------------------------------------------------------------
FPGA_PIN_MAP = [
    (1,  "VCCIO_2",           "+3V3",            "Bank 2 I/O supply"),
    (2,  "IOB_6a",            "FPGA_CLK_12M",    "12 MHz oscillator input (SB_GB clock)"),
    (3,  "IOB_9b",            "SPI_SCK",         "FT232H MPSSE SCLK"),
    (4,  "IOB_8a",            "SPI_MOSI",        "FT232H MPSSE MOSI"),
    (5,  "VCC",               "+1V2",            "Core supply"),
    (6,  "IOB_13b",           "SPI_MISO",        "FT232H MPSSE MISO"),
    (7,  "CDONE",             "FPGA_CDONE",      "Configuration done -> FT232H ACBUS1"),
    (8,  "~{CRESET}",         "FPGA_CRESET_N",   "Active-low config reset <- FT232H ACBUS0"),
    (9,  "IOB_16a",           "SPI_CS_N",        "FT232H MPSSE CS#"),
    (10, "IOB_18a",           "ADC_CS_N",        "MCP3208 CS#"),
    (11, "IOB_20a",           "ADC_SCLK",        "MCP3208 SCLK"),
    (12, "IOB_22a",           "ADC_MOSI",        "MCP3208 DIN"),
    (13, "IOB_24a",           "ADC_MISO",        "MCP3208 DOUT"),
    (14, "IOB_32a_SPI_SO",    "FLASH_SO",        "W25Q32 DO/IO1"),
    (15, "IOB_34a_SPI_SCK",   "FLASH_SCK",       "W25Q32 CLK"),
    (16, "IOB_35b_SPI_SS",    "FLASH_CS_N",      "W25Q32 CS#"),
    (17, "IOB_33b_SPI_SI",    "FLASH_SI",        "W25Q32 DI/IO0"),
    (18, "IOB_31b",           "PWM0",            "PWM output 0"),
    (19, "IOB_29b",           "PWM1",            "PWM output 1"),
    (20, "IOB_25b_G3",        "PWM2",            "PWM output 2"),
    (21, "IOB_23b",           "PWM3",            "PWM output 3"),
    (22, "SPI_VCCIO1",        "+3V3",            "SPI bank 1 I/O supply"),
    (23, "IOT_37a",           "GPIO0",           "GPIO 0"),
    (24, "VPP_2V5",           "+2V5",            "2.5 V configuration/OTP supply"),
    (25, "IOT_36b",           "GPIO1",           "GPIO 1"),
    (26, "IOT_39a",           "GPIO2",           "GPIO 2"),
    (27, "IOT_38b",           "GPIO3",           "GPIO 3"),
    (28, "IOT_41a",           "GPIO4",           "GPIO 4"),
    (29, "VCCPLL",            "+1V2",            "PLL supply"),
    (30, "VCC",               "+1V2",            "Core supply"),
    (31, "IOT_42b",           "GPIO5",           "GPIO 5"),
    (32, "IOT_43a",           "GPIO6",           "GPIO 6"),
    (33, "VCCIO_0",           "+3V3",            "Bank 0 I/O supply"),
    (34, "IOT_44b",           "GPIO7",           "GPIO 7"),
    (35, "IOT_46b_G0",        "USER_BTN_N",      "Active-low user push button"),
    (36, "IOT_48b",           None,              "Unused"),
    (37, "IOT_45a_G1",        None,              "Unused"),
    (38, "IOT_50b",           None,              "Unused"),
    (39, "RGB0",              "LED_RGB0",        "SB_RGBA_DRV RGB0 (open drain)"),
    (40, "RGB1",              "LED_RGB1",        "SB_RGBA_DRV RGB1 (open drain)"),
    (41, "RGB2",              "LED_RGB2",        "SB_RGBA_DRV RGB2 (open drain)"),
    (42, "IOT_51a",           None,              "Unused"),
    (43, "IOT_49a",           "EXT_TRIG",        "External ADC trigger input"),
    (44, "IOB_3b_G6",         None,              "Unused"),
    (45, "IOB_5b",            "ADC_DONE",        "ADC activity / done indicator"),
    (46, "IOB_0a",            None,              "Unused"),
    (47, "IOB_2a",            None,              "Unused"),
    (48, "IOB_4a",            None,              "Unused"),
    (49, "GND",               "GND",             "Ground / exposed thermal pad"),
]

# -----------------------------------------------------------------------------
# FT232H pin map: (physical pin, symbol pin name, net, notes)
# -----------------------------------------------------------------------------
FT232H_PIN_MAP = [
    (1,  "XCSI",     "FTDI_XCSI",       "12 MHz crystal input"),
    (2,  "XCSO",     "FTDI_XCSO",       "12 MHz crystal output"),
    (3,  "VPHY",     "+3V3",            "USB PHY supply (3.3 V)"),
    (4,  "AGND",     "GND",             "Analog ground"),
    (5,  "REF",      "FTDI_REF",        "Internal reference bypass, 0.1 uF to AGND - verify with datasheet"),
    (6,  "DM",       "FTDI_DM",         "USB D- (through USBLC6)"),
    (7,  "DP",       "FTDI_DP",         "USB D+ (through USBLC6)"),
    (8,  "VPLL",     "+3V3",            "PLL supply (3.3 V)"),
    (9,  "AGND",     "GND",             "Analog ground"),
    (10, "GND",      "GND",             "Digital ground"),
    (11, "GND",      "GND",             "Digital ground"),
    (12, "VCCIO",    "+3V3",            "I/O bank supply"),
    (13, "ADBUS0",   "SPI_SCK",         "MPSSE SCLK"),
    (14, "ADBUS1",   "SPI_MOSI",        "MPSSE MOSI"),
    (15, "ADBUS2",   "SPI_MISO",        "MPSSE MISO"),
    (16, "ADBUS3",   "SPI_CS_N",        "MPSSE CS#"),
    (17, "ADBUS4",   None,              "Unused"),
    (18, "ADBUS5",   None,              "Unused"),
    (19, "ADBUS6",   None,              "Unused"),
    (20, "ADBUS7",   None,              "Unused"),
    (21, "ACBUS0",   "FTDI_CRESET_N",   "FPGA config reset via 1 k series resistor"),
    (22, "GND",      "GND",             "Digital ground"),
    (23, "GND",      "GND",             "Digital ground"),
    (24, "VCCIO",    "+3V3",            "I/O bank supply"),
    (25, "ACBUS1",   "FPGA_CDONE",      "FPGA configuration done input"),
    (26, "ACBUS2",   None,              "Unused"),
    (27, "ACBUS3",   None,              "Unused"),
    (28, "ACBUS4",   None,              "Unused"),
    (29, "ACBUS5",   None,              "Unused"),
    (30, "ACBUS6",   None,              "Unused"),
    (31, "ACBUS7",   None,              "Unused"),
    (32, "ACBUS8",   None,              "Unused"),
    (33, "ACBUS9",   None,              "Unused"),
    (34, "~{RESET}", "FTDI_RESET_N",    "Active-low reset, 0.1 uF to GND"),
    (35, "GND",      "GND",             "Digital ground"),
    (36, "GND",      "GND",             "Digital ground"),
    (37, "VCCA",     "+3V3",            "Analog supply (3.3 V)"),
    (38, "VCCCORE",  "+1V8_CORE",       "Internal 1.8 V core rail, decoupling only - verify with datasheet"),
    (39, "VCCD",     "+3V3",            "3.3 V supply / internal LDO output - verify single-supply hookup"),
    (40, "VREGIN",   "+3V3",            "3.3 V single-supply hookup (verify against FTDI datasheet)"),
    (41, "AGND",     "GND",             "Analog ground"),
    (42, "TEST",     "GND",             "Factory test pin, tie low"),
    (43, "EEDATA",   "GND",             "EEPROM data, tie low"),
    (44, "EECLK",    "GND",             "EEPROM clock, tie low"),
    (45, "EECS",     "GND",             "EEPROM CS, tie low"),
    (46, "VCCIO",    "+3V3",            "I/O bank supply"),
    (47, "GND",      "GND",             "Digital ground"),
    (48, "GND",      "GND",             "Digital ground"),
    # Footprint exposed pad 49 is tied to GND in the PCB; the KiCad symbol
    # exposes pins 1..48 only.
]


# -----------------------------------------------------------------------------
# Component definitions
#
# Each component entry:
#   ref, lib_id, value, footprint, mpn, description,
#   sch: (x, y, rotation)
#   pcb: (x, y, rotation)
#   pins: {pin_number: net_name | None}
# -----------------------------------------------------------------------------
def _component(ref, lib_id, value, footprint, mpn, desc, sch, pcb, pins):
    return dict(ref=ref, lib_id=lib_id, value=value, footprint=footprint,
                mpn=mpn, desc=desc, sch=sch, pcb=pcb, pins=pins)


def _res(ref, value, sch, pcb, p1, p2, mpn="RC0603FR-07", desc="Resistor 0603 1%"):
    return _component(ref, "Device:R", value, "Resistor_SMD:R_0603_1608Metric",
                      mpn, desc, sch, pcb, {"1": p1, "2": p2})


def _cap(ref, value, sch, pcb, p1, p2, footprint="Capacitor_SMD:C_0603_1608Metric",
         mpn="CC0603KRX7R9BB", desc="Ceramic capacitor 0603"):
    return _component(ref, "Device:C", value, footprint, mpn, desc,
                      sch, pcb, {"1": p1, "2": p2})


def _build_components():
    c = []

    # ---- USB-C connector & ESD protection ----------------------------------
    c.append(_component(
        "J1", "Connector:USB_C_Receptacle_USB2.0_16P",
        "USB_C_16P", "Connector_USB:USB_C_Receptacle_GCT_USB4085",
        "USB4085-GF-A", "USB Type-C 16-pin receptacle",
        (30, 40, 0), (10, 32.5, 0),
        {"A1": "GND", "A4": "+5V_USB", "A5": "USB_CC1", "A6": "USB_D_P",
         "A7": "USB_D_N", "A8": None, "A9": "+5V_USB", "A12": "GND",
         "B1": "GND", "B4": "+5V_USB", "B5": "USB_CC2", "B6": "USB_D_P",
         "B7": "USB_D_N", "B8": None, "B9": "+5V_USB", "B12": "GND",
         "SH": "GND"}))
    c.append(_component(
        "U1", "Power_Protection:USBLC6-2SC6",
        "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
        "USBLC6-2SC6", "USB 2.0 ESD protection",
        (65, 40, 0), (22, 26, 0),
        {"1": "USB_D_P", "2": "GND", "3": "USB_D_N",
         "4": "FTDI_DM", "5": "+5V_USB", "6": "FTDI_DP"}))
    c.append(_res("R1", "5.1k", (35, 58, 0), (15, 20, 0), "USB_CC1", "GND",
                  desc="USB-C CC1 pull-down 5.1k"))
    c.append(_res("R2", "5.1k", (45, 58, 0), (15, 25, 0), "USB_CC2", "GND",
                  desc="USB-C CC2 pull-down 5.1k"))
    c.append(_cap("C1", "10u", (30, 25, 0), (21, 39, 0), "+5V_USB", "GND",
                  "Capacitor_SMD:C_0805_2012Metric", "CC0805KRX7R9BB104",
                  "USB VBUS bulk capacitor"))

    # ---- FT232H USB-SPI bridge ---------------------------------------------
    ft_pins = {str(pin): net for pin, _name, net, _note in FT232H_PIN_MAP}
    c.append(_component(
        "U2", "Interface_USB:FT232H", "FT232H",
        "Package_DFN_QFN:QFN-48-1EP_7x7mm_P0.5mm_EP5.15x5.15mm",
        "FT232H", "USB 2.0 Hi-Speed to MPSSE SPI bridge, QFN-48",
        (130, 80, 0), (36, 32.5, 0), ft_pins))

    # FT232H 12 MHz crystal + load capacitors
    c.append(_component(
        "Y1", "Device:Crystal", "12.000MHz",
        "Crystal:Crystal_SMD_3215-2Pin_3.2x1.5mm",
        "ECS-120-18-5PX", "12 MHz parallel-resonant crystal (18 pF load)",
        (100, 25, 0), (36, 16, 0), {"1": "FTDI_XCSI", "2": "FTDI_XCSO"}))
    c.append(_cap("C2", "18p", (95, 35, 0), (32, 14, 0), "FTDI_XCSI", "GND",
                  mpn="CC0603JRNPO9BN180", desc="FTDI crystal load capacitor"))
    c.append(_cap("C3", "18p", (105, 35, 0), (40, 14, 0), "FTDI_XCSO", "GND",
                  mpn="CC0603JRNPO9BN180", desc="FTDI crystal load capacitor"))
    c.append(_res("R3", "1M", (100, 15, 0), (36, 12, 0), "FTDI_XCSI", "FTDI_XCSO",
                  desc="FTDI crystal feedback resistor"))

    # FT232H decoupling & configuration
    c.append(_cap("C4", "0.1u", (95, 50, 0), (28, 20, 0), "FTDI_REF", "GND",
                  desc="FT232H REF bypass"))
    c.append(_cap("C5", "0.1u", (95, 58, 0), (28, 44, 0), "FTDI_RESET_N", "GND",
                  desc="FT232H RESET# filter"))
    c.append(_cap("C6", "4.7u", (160, 45, 0), (45, 44, 0), "+3V3", "GND",
                  "Capacitor_SMD:C_0805_2012Metric", "CC0805KRX7R9BB475",
                  "VCCD bulk decoupling"))
    c.append(_cap("C7", "0.1u", (160, 55, 0), (45, 39, 0), "+1V8_CORE", "GND",
                  desc="VCCCORE decoupling"))
    c.append(_cap("C8", "0.1u", (160, 65, 0), (31, 20, 0), "+3V3", "GND",
                  desc="VPHY decoupling"))
    c.append(_cap("C9", "0.1u", (160, 75, 0), (31, 44, 0), "+3V3", "GND",
                  desc="VCCA decoupling"))
    c.append(_cap("C10", "0.1u", (160, 85, 0), (28, 35, 0), "+3V3", "GND",
                  desc="VCCIO decoupling"))
    c.append(_cap("C11", "0.1u", (160, 95, 0), (44, 20, 0), "+3V3", "GND",
                  desc="VPLL decoupling"))
    c.append(_res("R4", "1k", (165, 110, 0), (47, 26, 0),
                  "FTDI_CRESET_N", "FPGA_CRESET_N",
                  desc="FTDI ACBUS0 to FPGA CRESET# series resistor"))
    c.append(_res("R5", "10k", (175, 110, 0), (50, 22, 0),
                  "+3V3", "FPGA_CRESET_N",
                  desc="FPGA CRESET# pull-up"))
    c.append(_res("R6", "10k", (175, 120, 0), (50, 43, 0),
                  "+3V3", "FPGA_CDONE",
                  desc="FPGA CDONE pull-up"))

    # ---- 3.3 V / 2.5 V / 1.2 V LDO regulators ------------------------------
    c.append(_component(
        "U3", "Regulator_Linear:AP2112K-3.3", "AP2112K-3.3",
        "Package_TO_SOT_SMD:SOT-23-5", "AP2112K-3.3TRG1",
        "3.3 V 600 mA LDO from USB 5 V",
        (40, 150, 0), (14, 54, 0),
        {"1": "+5V_USB", "2": "GND", "3": "+5V_USB", "4": None, "5": "+3V3"}))
    c.append(_component(
        "U4", "Regulator_Linear:AP2112K-2.5", "AP2112K-2.5",
        "Package_TO_SOT_SMD:SOT-23-5", "AP2112K-2.5TRG1",
        "2.5 V 600 mA LDO (FPGA VPP_2V5 / VREF feed)",
        (40, 175, 0), (22, 54, 0),
        {"1": "+3V3", "2": "GND", "3": "+3V3", "4": None, "5": "+2V5"}))
    c.append(_component(
        "U5", "Regulator_Linear:AP2112K-1.2", "AP2112K-1.2",
        "Package_TO_SOT_SMD:SOT-23-5", "AP2112K-1.2TRG1",
        "1.2 V 600 mA LDO (FPGA core)",
        (40, 200, 0), (30, 54, 0),
        {"1": "+3V3", "2": "GND", "3": "+3V3", "4": None, "5": "+1V2"}))
    c.append(_cap("C12", "10u", (60, 150, 0), (14, 59, 0), "+3V3", "GND",
                  "Capacitor_SMD:C_0805_2012Metric", "CC0805KRX7R9BB106",
                  "3.3 V bulk capacitor"))
    c.append(_cap("C13", "1u", (60, 175, 0), (22, 59, 0), "+2V5", "GND",
                  "Capacitor_SMD:C_0805_2012Metric", "CC0805KRX7R9BB105",
                  "2.5 V bulk capacitor"))
    c.append(_cap("C14", "10u", (60, 200, 0), (30, 59, 0), "+1V2", "GND",
                  "Capacitor_SMD:C_0805_2012Metric", "CC0805KRX7R9BB106",
                  "1.2 V bulk capacitor"))
    c.append(_cap("C15", "0.1u", (80, 150, 0), (18, 57, 0), "+3V3", "GND",
                  desc="3.3 V LDO output bypass"))
    c.append(_cap("C16", "0.1u", (80, 175, 0), (26, 57, 0), "+2V5", "GND",
                  desc="2.5 V LDO output bypass"))
    c.append(_cap("C17", "0.1u", (80, 200, 0), (34, 57, 0), "+1V2", "GND",
                  desc="1.2 V LDO output bypass"))

    # ---- iCE40UP5K FPGA ----------------------------------------------------
    fp_pins = {str(pin): net for pin, _pcf, net, _note in FPGA_PIN_MAP}
    c.append(_component(
        "U6", "FPGA_Lattice:ICE40UP5K-SG48ITR", "ICE40UP5K-SG48ITR",
        "Package_DFN_QFN:QFN-48-1EP_7x7mm_P0.5mm_EP5.6x5.6mm",
        "ICE40UP5K-SG48ITR", "iCE40 UltraPlus 5K FPGA, QFN-48",
        (265, 110, 0), (60, 32.5, 0), fp_pins))

    # 12 MHz oscillator for FPGA
    c.append(_component(
        "Y2", "Oscillator:ASE-xxxMHz", "12.000MHz",
        "Oscillator:Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm",
        "ASE-12.000MHz-LR", "12 MHz 3.3 V CMOS oscillator",
        (225, 25, 0), (60, 18, 0),
        {"1": "+3V3", "2": "GND", "3": "FPGA_CLK_12M", "4": "+3V3"}))
    c.append(_cap("C18", "0.1u", (225, 38, 0), (65, 16, 0), "+3V3", "GND",
                  desc="Oscillator supply bypass"))

    # FPGA supply decoupling
    c.append(_cap("C19", "0.1u", (225, 50, 0), (53, 23, 0), "+1V2", "GND",
                  desc="FPGA VCC decoupling"))
    c.append(_cap("C20", "0.1u", (225, 60, 0), (67, 24, 0), "+1V2", "GND",
                  desc="FPGA VCCPLL decoupling"))
    c.append(_cap("C21", "0.1u", (225, 70, 0), (53, 42, 0), "+2V5", "GND",
                  desc="FPGA VPP_2V5 decoupling"))
    c.append(_cap("C22", "0.1u", (225, 80, 0), (67, 42, 0), "+3V3", "GND",
                  desc="FPGA VCCIO_0 decoupling"))
    c.append(_cap("C23", "0.1u", (225, 90, 0), (53, 20, 0), "+3V3", "GND",
                  desc="FPGA VCCIO_2 decoupling"))
    c.append(_cap("C24", "0.1u", (225, 100, 0), (67, 20, 0), "+3V3", "GND",
                  desc="FPGA SPI_VCCIO1 decoupling"))

    # ---- W25Q32 SPI configuration flash ------------------------------------
    c.append(_component(
        "U7", "Memory_Flash:W25Q32JVSS", "W25Q32JVSS",
        "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm",
        "W25Q32JVSSIQ", "32 Mbit SPI flash for FPGA configuration",
        (345, 55, 0), (78, 20, 0),
        {"1": "FLASH_CS_N", "2": "FLASH_SO", "3": "+3V3", "4": "GND",
         "5": "FLASH_SI", "6": "FLASH_SCK", "7": "+3V3", "8": "+3V3"}))
    c.append(_cap("C25", "0.1u", (345, 75, 0), (78, 15, 0), "+3V3", "GND",
                  desc="Flash VCC decoupling"))
    c.append(_res("R7", "10k", (345, 90, 0), (85, 17, 0),
                  "+3V3", "FLASH_CS_N", desc="Flash CS# pull-up"))

    # ---- MCP3208 12-bit 8-channel ADC + LM4040-2.5 reference ---------------
    c.append(_component(
        "U8", "Analog_ADC:MCP3208", "MCP3208",
        "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
        "MCP3208-CI/SL", "12-bit 8-channel SPI ADC",
        (345, 155, 0), (78, 44, 0),
        {"1": "ADC_CH0", "2": "ADC_CH1", "3": "ADC_CH2", "4": "ADC_CH3",
         "5": "ADC_CH4", "6": "ADC_CH5", "7": "ADC_CH6", "8": "ADC_CH7",
         "9": "GND", "10": "ADC_CS_N", "11": "ADC_MOSI", "12": "ADC_MISO",
         "13": "ADC_SCLK", "14": "GND", "15": "ADC_VREF", "16": "+3V3"}))
    c.append(_cap("C26", "0.1u", (325, 140, 0), (73, 36, 0), "+3V3", "GND",
                  desc="ADC VDD decoupling"))
    c.append(_cap("C27", "0.1u", (325, 190, 0), (73, 52, 0), "ADC_VREF", "GND",
                  desc="ADC VREF bypass"))
    c.append(_component(
        "U9", "Reference_Voltage:LM4040DBZ-2.5", "LM4040DBZ-2.5",
        "Package_TO_SOT_SMD:SOT-23", "LM4040DBZ-2.5",
        "2.5 V precision shunt voltage reference",
        (345, 220, 0), (78, 58, 0),
        {"1": "ADC_VREF", "2": "GND", "3": None}))
    c.append(_res("R8", "1k", (325, 220, 0), (84, 56, 0),
                  "+3V3", "ADC_VREF",
                  desc="LM4040 cathode bias resistor (verify current vs VREF load)"))

    # ---- Expansion headers -------------------------------------------------
    j2_pins = {
        "1": "+3V3",  "2": "GND",
        "3": "GPIO0", "4": "GPIO1",
        "5": "GPIO2", "6": "GPIO3",
        "7": "GPIO4", "8": "GPIO5",
        "9": "GPIO6", "10": "GPIO7",
        "11": "PWM0", "12": "PWM1",
        "13": "PWM2", "14": "PWM3",
        "15": "USER_BTN_N", "16": "EXT_TRIG",
        "17": "+2V5", "18": "ADC_DONE",
        "19": "+3V3", "20": "GND",
    }
    c.append(_component(
        "J2", "Connector_Generic:Conn_02x10_Odd_Even", "EXPANSION",
        "Connector_PinHeader_2.54mm:PinHeader_2x10_P2.54mm_Vertical",
        "PH2x10-2.54", "GPIO / PWM / control expansion header",
        (145, 235, 0), (48, 60.5, 90), j2_pins))
    j3_pins = {"1": "ADC_CH0", "2": "ADC_CH1", "3": "ADC_CH2", "4": "ADC_CH3",
               "5": "ADC_CH4", "6": "ADC_CH5", "7": "ADC_CH6", "8": "ADC_CH7",
               "9": "ADC_VREF", "10": "GND"}
    c.append(_component(
        "J3", "Connector_Generic:Conn_01x10", "ADC_INPUTS",
        "Connector_PinHeader_2.54mm:PinHeader_1x10_P2.54mm_Vertical",
        "PH1x10-2.54", "Analog inputs CH0..CH7, VREF, GND",
        (265, 235, 0), (87, 30, 0), j3_pins))

    # ---- RGB status LEDs (iCE40 open-drain RGB pins, active low) -----------
    for ref, net, color, pos in [
        ("D1", "LED_RGB0", "LED_RED",   (74, 8, 0)),
        ("D2", "LED_RGB1", "LED_GREEN", (78, 8, 0)),
        ("D3", "LED_RGB2", "LED_BLUE",  (82, 8, 0)),
    ]:
        c.append(_component(
            ref, "Device:LED", color, "LED_SMD:LED_0603_1608Metric",
            color, f"{color} status LED, anode to +3V3, cathode to {net}",
            (345, 250 + 10 * int(ref[1]), 0), pos,
            {"1": net, "2": "+3V3"}))

    return c


COMPONENTS = _build_components()
COMPONENTS_BY_REF = {c["ref"]: c for c in COMPONENTS}

# All nets, derived from the component pin connections
NETS = sorted({net for c in COMPONENTS for net in c["pins"].values() if net})

POWER_NETS = {"+3V3", "+2V5", "+1V2", "+1V8_CORE", "+5V_USB", "GND"}
ANALOG_NETS = {"ADC_VREF", "ADC_CH0", "ADC_CH1", "ADC_CH2", "ADC_CH3",
               "ADC_CH4", "ADC_CH5", "ADC_CH6", "ADC_CH7"}
HIGH_SPEED_NETS = {"SPI_SCK", "SPI_MOSI", "SPI_MISO", "SPI_CS_N", "FPGA_CLK_12M"}

# Net classes for .kicad_pro
NET_CLASSES = {
    "Default":  dict(track_width=0.25, clearance=0.15, via_diameter=0.60, via_drill=0.30),
    "Power":    dict(track_width=0.40, clearance=0.15, via_diameter=0.60, via_drill=0.30),
    "SPI":      dict(track_width=0.25, clearance=0.15, via_diameter=0.60, via_drill=0.30),
    "Analog":   dict(track_width=0.25, clearance=0.15, via_diameter=0.60, via_drill=0.30),
}


def net_class(name: str) -> str:
    if name in POWER_NETS:
        return "Power"
    if name in ANALOG_NETS:
        return "Analog"
    if name in HIGH_SPEED_NETS:
        return "SPI"
    return "Default"


def bom_rows():
    """Return aggregated BOM rows: (qty, references, value, mpn, footprint, desc)."""
    groups = {}
    for c in COMPONENTS:
        key = (c["value"], c["mpn"], c["footprint"], c["desc"])
        groups.setdefault(key, []).append(c["ref"])
    rows = []
    for (value, mpn, footprint, desc), refs in groups.items():
        rows.append((len(refs), ", ".join(refs), value, mpn, footprint, desc))
    return sorted(rows, key=lambda r: r[1])


def pcf_rows():
    """Return (pcf_pin_name, net, physical_pin, note) for signal pins only."""
    return [(pcf, net, pin, note)
            for pin, pcf, net, note in FPGA_PIN_MAP if net and net not in POWER_NETS]


if __name__ == "__main__":
    print(f"design_spec v{SPEC_VERSION}: {len(COMPONENTS)} components, "
          f"{len(NETS)} nets, {len(REGISTERS)} registers, {len(pcf_rows())} PCF signals")
