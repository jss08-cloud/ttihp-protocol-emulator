# SPDX-FileCopyrightText: © 2026 Sivasarvesh J
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles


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


async def load_program(dut, program_words):
    """Stream 16-bit instructions into imem over SPI (ui_in[0]=sck, ui_in[1]=mosi, ui_in[2]=cs_n)."""
    # Assert prog_cs_n low (ui_in[2] = 0), run_en = 0
    dut.ui_in.value = 0b0000_0000
    await ClockCycles(dut.clk, 5)

    for word in program_words:
        for bit_idx in range(15, -1, -1):
            mosi = (word >> bit_idx) & 1
            # SCK low with MOSI setup
            dut.ui_in.value = (mosi << 1) | 0
            await ClockCycles(dut.clk, 3)
            # SCK rising edge
            dut.ui_in.value = (mosi << 1) | 1
            await ClockCycles(dut.clk, 3)
        # Return SCK low between words
        dut.ui_in.value = 0b0000_0000
        await ClockCycles(dut.clk, 3)

    # Deassert prog_cs_n high (ui_in[2] = 1), keep run_en = 0
    dut.ui_in.value = 0b0000_0100
    await ClockCycles(dut.clk, 5)


@cocotb.test()
async def test_uart_tx_program(dut):
    dut._log.info("Start Reprogrammable Protocol Emulator UART TX test")

    # 50 MHz system clock (20 ns period)
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())

    # Reset
    dut.ena.value = 1
    dut.ui_in.value = 0b0000_0100  # prog_cs_n = 1 (idle)
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)

    # UART 8N1 transmitter program for byte 0x55 ('U'), 10 cycles per bit:
    # PC 0: SET_OUT tx_pins=4'b1111 (idle high)
    # PC 1: DELAY 9 (10 cycles total)
    # PC 2: LOAD_TX 0x55, bit_cnt=8 (LSB first)
    # PC 3: SET_OUT tx_pins=4'b1110 (START bit = 0 on uo_out[0])
    # PC 4: DELAY 8 (holds start bit 10 cycles before PC 5 drives bit 0)
    # PC 5: SHIFT_OUT (LSB first onto uo_out[0], decrements bit_cnt)
    # PC 6: DELAY 7 (holds data bit 10 cycles across loop)
    # PC 7: JMP_NZ PC=5 (while bit_cnt != 0)
    # PC 8: SET_OUT tx_pins=4'b1111 (STOP bit = 1 on uo_out[0])
    # PC 9: DELAY 9
    # PC 10: JMP PC=10 (halt cleanly)
    uart_program = [
        encode_instr(OP_SET_OUT,   0, 0x0F),  # 0
        encode_instr(OP_DELAY,     0, 9),     # 1
        encode_instr(OP_LOAD_TX,   8, 0x55),  # 2
        encode_instr(OP_SET_OUT,   0, 0x0E),  # 3: start bit (0)
        encode_instr(OP_DELAY,     0, 8),     # 4
        encode_instr(OP_SHIFT_OUT, 0, 0),     # 5: data bit
        encode_instr(OP_DELAY,     0, 7),     # 6
        encode_instr(OP_JMP,       1, 5),     # 7: loop if bit_cnt != 0
        encode_instr(OP_SET_OUT,   0, 0x0F),  # 8: stop bit (1)
        encode_instr(OP_DELAY,     0, 9),     # 9
        encode_instr(OP_JMP,       0, 10),    # 10: hold idle
    ]

    await load_program(dut, uart_program)

    # Enable execution: prog_cs_n = 1 (bit 2), run_en = 1 (bit 3)
    dut.ui_in.value = 0b0000_1100

    # Wait until status_busy (uo_out[4]) goes high and idle preamble finishes
    await ClockCycles(dut.clk, 14)

    # Sample middle of start bit, 8 data bits (0x55 = 1,0,1,0,1,0,1,0 LSB-first), and stop bit
    await ClockCycles(dut.clk, 5)
    sampled_bits = []
    for _ in range(10):
        tx_bit = int(dut.uo_out.value) & 1
        sampled_bits.append(tx_bit)
        await ClockCycles(dut.clk, 10)

    dut._log.info(f"Sampled UART 8N1 frame (Start + 8 Data + Stop): {sampled_bits}")
    expected_frame = [0, 1, 0, 1, 0, 1, 0, 1, 0, 1]
    assert sampled_bits == expected_frame, f"Expected {expected_frame}, got {sampled_bits}"
