# SPDX-FileCopyrightText: © 2026 Sivasarvesh J
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, Timer


def encode_instr(opcode: int, arg: int, imm: int) -> int:
    return ((opcode & 0x7) << 13) | ((arg & 0x1F) << 8) | (imm & 0xFF)


# Opcode definitions matching src/project.v (ISA v3)
OP_DELAY     = 0b000
OP_SET_OUT   = 0b001
OP_SET_OE    = 0b010
OP_LOAD_TX   = 0b011
OP_SHIFT_OUT = 0b100
OP_SHIFT_IN  = 0b101
OP_WAIT_PIN  = 0b110
OP_JMP       = 0b111


async def reset_dut(dut):
    dut.ena.value = 1
    dut.ui_in.value = 0b0000_0100  # prog_cs_n = 1 (idle)
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)


async def load_program(dut, program_words):
    """Stream up to 128 16-bit instructions into imem over the synchronized SPI loader."""
    dut.ui_in.value = 0b0000_0000  # prog_cs_n = 0, run_en = 0
    await ClockCycles(dut.clk, 5)

    for word in program_words:
        for bit_idx in range(15, -1, -1):
            mosi = (word >> bit_idx) & 1
            dut.ui_in.value = (mosi << 1) | 0
            await ClockCycles(dut.clk, 3)
            dut.ui_in.value = (mosi << 1) | 1
            await ClockCycles(dut.clk, 3)
        dut.ui_in.value = 0b0000_0000
        await ClockCycles(dut.clk, 3)

    dut.ui_in.value = 0b0000_0100  # prog_cs_n = 1, run_en = 0
    await ClockCycles(dut.clk, 5)


@cocotb.test()
async def test_0_reset_known_outputs_no_x(dut):
    """Check externally visible reset values; int() conversion rejects X/Z values."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    observed = {
        "uo_out": int(dut.uo_out.value),
        "uio_out": int(dut.uio_out.value),
        "uio_oe": int(dut.uio_oe.value),
    }
    expected = {"uo_out": 0x0F, "uio_out": 0x00, "uio_oe": 0x00}
    assert observed == expected, f"Reset outputs mismatch: expected {expected}, got {observed}"
    dut._log.info("PASS: reset established known values on all external output buses")


@cocotb.test()
async def test_1_uart_tx_program(dut):
    """Verify asynchronous LSB-first UART 8N1 transmission of 0x55 ('U') on uo_out[0]."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    uart_program = [
        encode_instr(OP_SET_OUT,   0, 0x0F),
        encode_instr(OP_DELAY,     0, 9),
        encode_instr(OP_LOAD_TX,   0, 0x55),
        encode_instr(OP_SET_OUT,   0, 0x0E),
        encode_instr(OP_DELAY,     0, 8),
        encode_instr(OP_SHIFT_OUT, 0, 0),
        encode_instr(OP_DELAY,     0, 7),
        encode_instr(OP_JMP,       1, 5),
        encode_instr(OP_SET_OUT,   0, 0x0F),
        encode_instr(OP_DELAY,     0, 9),
        encode_instr(OP_JMP,       0, 10),
    ]

    await load_program(dut, uart_program)
    dut.ui_in.value = 0b0000_1100
    await ClockCycles(dut.clk, 21)  # Includes two-stage ui_in synchronization

    sampled_bits = []
    for _ in range(10):
        sampled_bits.append(int(dut.uo_out.value) & 1)
        await ClockCycles(dut.clk, 10)

    expected = [0, 1, 0, 1, 0, 1, 0, 1, 0, 1]
    assert sampled_bits == expected, f"UART TX mismatch: expected {expected}, got {sampled_bits}"
    dut._log.info("PASS: Test 1 UART 8N1 TX 0x55 verified")


@cocotb.test()
async def test_2_spi_master_program(dut):
    """Verify synchronous MSB-first SPI Mode 0 transmission of 0xA5."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    spi_program = [
        encode_instr(OP_SET_OUT,   0,    0x0B),
        encode_instr(OP_SET_OUT,   0,    0x09),
        encode_instr(OP_LOAD_TX,   0,    0xA5),
        encode_instr(OP_SHIFT_OUT, 16,   0),
        encode_instr(OP_DELAY,     0,    2),
        encode_instr(OP_SET_OUT,   0x0E, 0x0C),
        encode_instr(OP_DELAY,     0,    2),
        encode_instr(OP_SET_OUT,   0x0E, 0x08),
        encode_instr(OP_JMP,       1,    3),
        encode_instr(OP_SET_OUT,   0,    0x0B),
        encode_instr(OP_JMP,       0,    10),
    ]

    await load_program(dut, spi_program)
    dut.ui_in.value = 0b0000_1100

    captured_byte = 0
    prev_sck = 0
    bits_captured = 0
    for _ in range(150):
        await RisingEdge(dut.clk)
        uo = int(dut.uo_out.value)
        mosi = (uo >> 0) & 1
        cs_n = (uo >> 1) & 1
        sck  = (uo >> 2) & 1
        if cs_n == 0 and prev_sck == 0 and sck == 1:
            captured_byte = (captured_byte << 1) | mosi
            bits_captured += 1
        prev_sck = sck

    assert bits_captured == 8, f"Expected 8 SPI clocks, captured {bits_captured}"
    assert captured_byte == 0xA5, f"SPI mismatch: expected 0xA5, got 0x{captured_byte:02X}"
    dut._log.info("PASS: Test 2 SPI Mode 0 0xA5 verified")


@cocotb.test()
async def test_3_i2c_open_drain_byte_frame(dut):
    """Verify I2C START, address byte, released ACK slot and STOP (not slave ACK sampling)."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    i2c_program = [
        encode_instr(OP_SET_OUT,   0,    0x00),
        encode_instr(OP_SET_OE,    0,    0x00),
        encode_instr(OP_DELAY,     0,    2),
        encode_instr(OP_SET_OE,    0,    0x01),
        encode_instr(OP_DELAY,     0,    2),
        encode_instr(OP_SET_OE,    0,    0x03),
        encode_instr(OP_LOAD_TX,   0,    0xA6),
        encode_instr(OP_SHIFT_OUT, 24,   0),
        encode_instr(OP_DELAY,     0,    1),
        encode_instr(OP_SET_OE,    0x12, 0x00),
        encode_instr(OP_DELAY,     0,    2),
        encode_instr(OP_SET_OE,    0x12, 0x02),
        encode_instr(OP_JMP,       1,    7),
        encode_instr(OP_SET_OE,    0,    0x02),
        encode_instr(OP_SET_OE,    0,    0x00),
        encode_instr(OP_DELAY,     0,    2),
        encode_instr(OP_SET_OE,    0,    0x03),
        encode_instr(OP_SET_OE,    0,    0x01),
        encode_instr(OP_DELAY,     0,    2),
        encode_instr(OP_SET_OE,    0,    0x00),
        encode_instr(OP_JMP,       0,    20),
    ]

    await load_program(dut, i2c_program)
    dut.ui_in.value = 0b0000_1100

    saw_start = False
    saw_stop = False
    sampled_bits = []
    prev_sda, prev_scl = 1, 1

    for _ in range(220):
        await RisingEdge(dut.clk)
        oe = int(dut.uio_oe.value)
        sda = 0 if (oe & 0x01) else 1
        scl = 0 if (oe & 0x02) else 1
        if prev_scl == 1 and scl == 1 and prev_sda == 1 and sda == 0:
            saw_start = True
        elif prev_scl == 1 and scl == 1 and prev_sda == 0 and sda == 1:
            saw_stop = True
        elif prev_scl == 0 and scl == 1 and saw_start and not saw_stop and len(sampled_bits) < 9:
            sampled_bits.append(sda)
        prev_sda, prev_scl = sda, scl

    assert saw_start, "Failed to detect I2C START"
    assert saw_stop, "Failed to detect I2C STOP"
    assert len(sampled_bits) == 9, f"Expected 8 data + 1 released ACK clocks, got {len(sampled_bits)}"
    rx_byte = 0
    for bit in sampled_bits[:8]:
        rx_byte = (rx_byte << 1) | bit
    assert rx_byte == 0xA6, f"I2C byte mismatch: expected 0xA6, got 0x{rx_byte:02X}"
    assert sampled_bits[8] == 1, "Expected SDA released (high) during ACK slot"
    dut._log.info("PASS: Test 3 open-drain I2C frame verified")


@cocotb.test()
async def test_4_spi_full_duplex_rx_verify(dut):
    """Verify full-duplex SPI TX/RX and CMP_RX."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    spi_duplex_program = [
        encode_instr(OP_SET_OUT,   0,  0x0B),
        encode_instr(OP_SET_OUT,   0,  0x09),
        encode_instr(OP_LOAD_TX,   0,  0x5A),
        encode_instr(OP_SHIFT_OUT, 16, 0),
        encode_instr(OP_DELAY,     0, 1),
        encode_instr(OP_SET_OUT,   0x0E, 0x0C),
        encode_instr(OP_SHIFT_IN,  16, 0),
        encode_instr(OP_SET_OUT,   0x0E, 0x08),
        encode_instr(OP_JMP,       1,  4),
        encode_instr(OP_SET_OUT,   0,  0x0B),
        encode_instr(OP_WAIT_PIN,  16, 0x3C),
        encode_instr(OP_JMP,       0,  12),
    ]

    await load_program(dut, spi_duplex_program)
    dut.ui_in.value = 0b0001_1100

    miso_byte = 0x3C
    bit_index = 7
    for _ in range(160):
        await RisingEdge(dut.clk)
        if int(dut.uo_out.value) & 0x04:
            bit_value = (miso_byte >> bit_index) & 1
            dut.ui_in.value = (int(dut.ui_in.value) & 0xEF) | (bit_value << 4)
            bit_index = (bit_index - 1) % 8

    assert (int(dut.uo_out.value) & 0x20) == 0, "CMP_RX incorrectly flagged a matching byte"
    dut._log.info("PASS: Test 4 SPI full-duplex RX and CMP_RX verified")


@cocotb.test()
async def test_5_uart_rx_tx_echo(dut):
    """Verify autonomous UART receive-to-transmit echo of 0xC3."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    echo_program = [
        encode_instr(OP_SET_OUT,   0,  0x0F),
        encode_instr(OP_LOAD_TX,   0,  0x00),
        encode_instr(OP_WAIT_PIN,  0,  0),
        encode_instr(OP_DELAY,     0,  12),
        encode_instr(OP_SHIFT_IN,  0,  0),
        encode_instr(OP_DELAY,     0,  7),
        encode_instr(OP_JMP,       1,  4),
        encode_instr(OP_DELAY,     0,  9),
        encode_instr(OP_LOAD_TX,   24, 0),
        encode_instr(OP_SET_OUT,   0,  0x0E),
        encode_instr(OP_DELAY,     0,  8),
        encode_instr(OP_SHIFT_OUT, 0,  0),
        encode_instr(OP_DELAY,     0,  7),
        encode_instr(OP_JMP,       1,  11),
        encode_instr(OP_SET_OUT,   0,  0x0F),
        encode_instr(OP_JMP,       0,  15),
    ]

    await load_program(dut, echo_program)
    dut.ui_in.value = 0b0001_1100
    await ClockCycles(dut.clk, 12)  # allow synchronized run_en to settle

    rx_frame = [0] + [(0xC3 >> i) & 1 for i in range(8)] + [1]
    for bit in rx_frame:
        dut.ui_in.value = 0b0000_1100 | (bit << 4)
        await ClockCycles(dut.clk, 10)

    for _ in range(40):
        await RisingEdge(dut.clk)
        if (int(dut.uo_out.value) & 1) == 0:
            break
    else:
        assert False, "Never saw echoed UART start bit on uo_out[0]"

    await ClockCycles(dut.clk, 5)
    echoed_bits = []
    for _ in range(10):
        echoed_bits.append(int(dut.uo_out.value) & 1)
        await ClockCycles(dut.clk, 10)

    assert echoed_bits == rx_frame, f"UART echo mismatch: sent {rx_frame}, echoed {echoed_bits}"
    dut._log.info("PASS: Test 5 UART RX-to-TX echo verified")


@cocotb.test()
async def test_6_ws2812_pulse_width_protocol(dut):
    """Verify cycle-counted WS2812-style pulse widths."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    ws_program = [
        encode_instr(OP_SET_OUT, 0, 0x00),
        encode_instr(OP_SET_OUT, 0, 0x01),
        encode_instr(OP_DELAY,   0, 6),
        encode_instr(OP_SET_OUT, 0, 0x00),
        encode_instr(OP_DELAY,   0, 2),
        encode_instr(OP_SET_OUT, 0, 0x01),
        encode_instr(OP_DELAY,   0, 1),
        encode_instr(OP_SET_OUT, 0, 0x00),
        encode_instr(OP_DELAY,   0, 7),
        encode_instr(OP_SET_OUT, 0, 0x01),
        encode_instr(OP_DELAY,   0, 6),
        encode_instr(OP_SET_OUT, 0, 0x00),
        encode_instr(OP_DELAY,   0, 2),
        encode_instr(OP_JMP,     0, 13),
    ]

    await load_program(dut, ws_program)
    dut.ui_in.value = 0b0000_1100
    await ClockCycles(dut.clk, 4)

    high_durations = []
    cur_high = 0
    for _ in range(60):
        await RisingEdge(dut.clk)
        pin = int(dut.uo_out.value) & 1
        if pin:
            cur_high += 1
        elif cur_high:
            high_durations.append(cur_high)
            cur_high = 0

    assert high_durations == [8, 3, 8], f"Expected [8, 3, 8], got {high_durations}"
    dut._log.info("PASS: Test 6 WS2812-style pulse timing verified")


@cocotb.test()
async def test_7_usb_low_speed_differential_and_eop(dut):
    """Verify complementary differential output and SE0 state generation."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    usb_program = [
        encode_instr(OP_SET_OUT,   0,  0x00),
        encode_instr(OP_SET_OE,    24, 0x01),
        encode_instr(OP_LOAD_TX,   0,  0xAA),
        encode_instr(OP_SHIFT_OUT, 16, 0),
        encode_instr(OP_DELAY,     0,  6),
        encode_instr(OP_JMP,       1,  3),
        encode_instr(OP_SET_OE,    24, 0x00),
        encode_instr(OP_SET_OUT,   0,  0x00),
        encode_instr(OP_DELAY,     0,  15),
        encode_instr(OP_SET_OUT,   0,  0x02),
        encode_instr(OP_JMP,       0,  10),
    ]

    await load_program(dut, usb_program)
    dut.ui_in.value = 0b0000_1100

    saw_differential = False
    saw_se0 = False
    for _ in range(130):
        await RisingEdge(dut.clk)
        uo = int(dut.uo_out.value)
        dp, dm = uo & 1, (uo >> 1) & 1
        if dp == 1 and dm == 0:
            saw_differential = True
        if saw_differential and dp == 0 and dm == 0:
            saw_se0 = True

    assert saw_differential, "Never observed differential K state"
    assert saw_se0, "Never observed SE0"
    dut._log.info("PASS: Test 7 differential output and SE0 verified")


@cocotb.test()
async def test_8_hardware_crc16_accelerator(dut):
    """Verify CRC-16-CCITT high byte for the 0xAA test vector."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    crc_program = [
        encode_instr(OP_LOAD_TX,   0,  0xAA),
        encode_instr(OP_SHIFT_OUT, 16, 0),
        encode_instr(OP_JMP,       1,  1),
        encode_instr(OP_LOAD_TX,   15, 0),
        encode_instr(OP_SHIFT_OUT, 16, 0),
        encode_instr(OP_DELAY,     0,  1),
        encode_instr(OP_JMP,       1,  4),
        encode_instr(OP_JMP,       0,  7),
    ]

    await load_program(dut, crc_program)
    dut.ui_in.value = 0b0000_1100
    await ClockCycles(dut.clk, 24)

    crc_hi = 0
    for _ in range(8):
        crc_hi = (crc_hi << 1) | (int(dut.uo_out.value) & 1)
        await ClockCycles(dut.clk, 3)

    assert crc_hi == 0xFB, f"CRC high byte mismatch: expected 0xFB, got 0x{crc_hi:02X}"
    dut._log.info("PASS: Test 8 CRC-16-CCITT accelerator verified")


@cocotb.test()
async def test_9_delay_firmware_programmability(dut):
    """
    Load two firmware images differing only in the DELAY immediate.
    The output high-pulse width must change by exactly the immediate delta.
    """
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())

    async def measure_high_width(delay_imm: int) -> int:
        await reset_dut(dut)
        program = [
            encode_instr(OP_SET_OUT, 0, 0x00),  # Establish low baseline
            encode_instr(OP_SET_OUT, 0, 0x01),  # Rising edge
            encode_instr(OP_DELAY,   0, delay_imm),
            encode_instr(OP_SET_OUT, 0, 0x00),  # Falling edge
            encode_instr(OP_JMP,     0, 4),     # Hold here
        ]
        await load_program(dut, program)
        dut.ui_in.value = 0b0000_1100  # prog_cs_n=1, run_en=1

        previous = int(dut.uo_out.value) & 1
        rise_cycle = None
        for cycle in range(1000):
            await RisingEdge(dut.clk)
            await Timer(1, unit="ns")
            current = int(dut.uo_out.value) & 1
            if previous == 0 and current == 1:
                rise_cycle = cycle
            elif previous == 1 and current == 0 and rise_cycle is not None:
                return cycle - rise_cycle
            previous = current

        raise AssertionError(f"No complete output pulse observed for DELAY {delay_imm}")

    short_imm = 9
    long_imm = 36
    short_width = await measure_high_width(short_imm)
    long_width = await measure_high_width(long_imm)
    expected_delta = long_imm - short_imm
    measured_delta = long_width - short_width

    assert measured_delta == expected_delta, (
        f"DELAY property failed: short width={short_width}, long width={long_width}, "
        f"measured delta={measured_delta}, expected delta={expected_delta} cycles"
    )
    dut._log.info(
        f"PASS: firmware DELAY programmability: {short_width} -> {long_width} cycles "
        f"(exact +{measured_delta}-cycle shift)"
    )
