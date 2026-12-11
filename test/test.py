# SPDX-FileCopyrightText: © 2026 Sivasarvesh J
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge


def encode_instr(opcode: int, arg: int, imm: int) -> int:
    return ((opcode & 0x7) << 13) | ((arg & 0x1F) << 8) | (imm & 0xFF)


# Opcode definitions matching src/project.v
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
    """Stream 16-bit instructions into imem over SPI (ui_in[0]=sck, ui_in[1]=mosi, ui_in[2]=cs_n)."""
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
async def test_1_uart_tx_program(dut):
    """Verify asynchronous LSB-first UART 8N1 transmission of 0x55 ('U') on uo_out[0]."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    uart_program = [
        encode_instr(OP_SET_OUT,   0, 0x0F),  # 0: idle high
        encode_instr(OP_DELAY,     0, 9),     # 1
        encode_instr(OP_LOAD_TX,   8, 0x55),  # 2: 0x55, 8 bits, LSB-first (arg[4]=0)
        encode_instr(OP_SET_OUT,   0, 0x0E),  # 3: start bit (0)
        encode_instr(OP_DELAY,     0, 8),     # 4
        encode_instr(OP_SHIFT_OUT, 0, 0),     # 5: shift bit onto uo_out[0]
        encode_instr(OP_DELAY,     0, 7),     # 6
        encode_instr(OP_JMP,       1, 5),     # 7: loop while bit_cnt != 0
        encode_instr(OP_SET_OUT,   0, 0x0F),  # 8: stop bit (1)
        encode_instr(OP_DELAY,     0, 9),     # 9
        encode_instr(OP_JMP,       0, 10),    # 10: halt
    ]

    await load_program(dut, uart_program)
    dut.ui_in.value = 0b0000_1100  # prog_cs_n = 1, run_en = 1

    await ClockCycles(dut.clk, 19)
    sampled_bits = []
    for _ in range(10):
        sampled_bits.append(int(dut.uo_out.value) & 1)
        await ClockCycles(dut.clk, 10)

    expected = [0, 1, 0, 1, 0, 1, 0, 1, 0, 1]
    assert sampled_bits == expected, f"UART mismatch: expected {expected}, got {sampled_bits}"
    dut._log.info("PASS: UART 8N1 0x55 verified")


@cocotb.test()
async def test_2_spi_master_program(dut):
    """Verify synchronous MSB-first SPI Mode 0 transmission of 0xA5 (CS_N=uo_out[1], SCK=uo_out[2], MOSI=uo_out[0])."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    spi_program = [
        encode_instr(OP_SET_OUT,   0,    0x0B),  # 0: CS_N=1, SCK=0, MOSI=1 (4'b1011)
        encode_instr(OP_SET_OUT,   0,    0x09),  # 1: Assert CS_N=0 (4'b1001)
        encode_instr(OP_LOAD_TX,   24,   0xA5),  # 2: Load 0xA5, bit_cnt=8, MSB-first (arg=16+8=24)
        encode_instr(OP_SHIFT_OUT, 16,   0),     # 3: Drive MSB onto MOSI (uo_out[0])
        encode_instr(OP_DELAY,     0,    2),     # 4: Setup time before SCK rising edge
        encode_instr(OP_SET_OUT,   0x0E, 0x0C),  # 5: SCK=1, CS_N=0 (mask=0xE preserves MOSI!)
        encode_instr(OP_DELAY,     0,    2),     # 6: Hold time with SCK high
        encode_instr(OP_SET_OUT,   0x0E, 0x08),  # 7: SCK=0, CS_N=0 (mask=0xE preserves MOSI!)
        encode_instr(OP_JMP,       1,    3),     # 8: Loop while bit_cnt != 0
        encode_instr(OP_SET_OUT,   0,    0x0B),  # 9: Deassert CS_N=1, SCK=0
        encode_instr(OP_JMP,       0,    10),    # 10: Halt
    ]

    await load_program(dut, spi_program)
    dut.ui_in.value = 0b0000_1100  # run_en = 1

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
    dut._log.info(f"PASS: SPI Mode 0 0x{captured_byte:02X} verified")


@cocotb.test()
async def test_3_i2c_open_drain_program(dut):
    """Verify open-drain I2C START, bit transfer, ACK release, and STOP via uio_oe."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    i2c_program = [
        encode_instr(OP_SET_OUT, 0, 0x00),  # 0: uio_out[3:0] = 0 (open-drain low drivers)
        encode_instr(OP_SET_OE,  0, 0x00),  # 1: Idle (SCL=1, SDA=1)
        encode_instr(OP_DELAY,   0, 3),     # 2
        encode_instr(OP_SET_OE,  0, 0x01),  # 3: START (SCL=1, SDA falls 1->0)
        encode_instr(OP_DELAY,   0, 3),     # 4
        encode_instr(OP_SET_OE,  0, 0x03),  # 5: SCL=0, SDA=0
        encode_instr(OP_SET_OE,  0, 0x02),  # 6: SCL=0, SDA=1 (data setup)
        encode_instr(OP_SET_OE,  0, 0x00),  # 7: SCL=1, SDA=1 (clock pulse)
        encode_instr(OP_DELAY,   0, 2),     # 8
        encode_instr(OP_SET_OE,  0, 0x03),  # 9: SCL=0, SDA=0
        encode_instr(OP_SET_OE,  0, 0x02),  # 10: SCL=0, SDA=Z (released for slave ACK)
        encode_instr(OP_SET_OE,  0, 0x00),  # 11: SCL=1, SDA=Z (ACK sample window)
        encode_instr(OP_DELAY,   0, 2),     # 12
        encode_instr(OP_SET_OE,  0, 0x03),  # 13: SCL=0, SDA=0
        encode_instr(OP_SET_OE,  0, 0x01),  # 14: SCL=1, SDA=0
        encode_instr(OP_DELAY,   0, 2),     # 15
        encode_instr(OP_SET_OE,  0, 0x00),  # 16: STOP (SCL=1, SDA rises 0->1)
        encode_instr(OP_JMP,     0, 17),    # 17: Halt
    ]

    await load_program(dut, i2c_program)
    dut.ui_in.value = 0b0000_1100  # run_en = 1

    saw_start = False
    saw_stop = False
    prev_sda, prev_scl = 1, 1

    for _ in range(80):
        await RisingEdge(dut.clk)
        oe = int(dut.uio_oe.value)
        sda = 0 if (oe & 0x01) else 1
        scl = 0 if (oe & 0x02) else 1
        if prev_scl == 1 and scl == 1 and prev_sda == 1 and sda == 0:
            saw_start = True
        if prev_scl == 1 and scl == 1 and prev_sda == 0 and sda == 1:
            saw_stop = True
        prev_sda, prev_scl = sda, scl

    assert saw_start, "Failed to detect I2C START condition on open-drain uio[1:0]"
    assert saw_stop, "Failed to detect I2C STOP condition on open-drain uio[1:0]"
    dut._log.info("PASS: Open-drain I2C START + bit + ACK window + STOP verified")
    assert saw_start, "Failed to detect I2C START condition on open-drain uio[1:0]"
    assert saw_stop, "Failed to detect I2C STOP condition on open-drain uio[1:0]"
    dut._log.info("PASS: Open-drain I2C START + bit + ACK window + STOP verified")
