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
OP_SET_OE    = 0b010  # arg=24: set diff_mode=imm[0]
OP_LOAD_TX   = 0b011  # arg=0: load tx_sr & reset CRC16; arg=8: set loop_cnt; arg=15: load CRC16 byte; arg=16+n: MOV_RX_TX
OP_SHIFT_OUT = 0b100  # arg[4]: 0=LSB, 1=MSB; arg[3]: 0=push-pull uo_out[0], 1=open-drain uio_oe[0]
OP_SHIFT_IN  = 0b101  # arg[4]: 0=LSB, 1=MSB; arg[1:0]: rx_mux pin
OP_WAIT_PIN  = 0b110  # arg[4]=0: wait sel_pin==arg[2]; arg[4]=1: CMP_RX (err_reg=1 if rx_sr!=imm)
OP_JMP       = 0b111  # arg[1:0]: 00=always, 01=while bit_cnt!=0, 10=while loop_cnt!=0


async def reset_dut(dut):
    dut.ena.value = 1
    dut.ui_in.value = 0b0000_0100  # prog_cs_n = 1 (idle)
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)


async def load_program(dut, program_words):
    """Stream 16-bit instructions into 128x16 imem over SPI (ui_in[0]=sck, ui_in[1]=mosi, ui_in[2]=cs_n)."""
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
        encode_instr(OP_LOAD_TX,   0, 0x55),  # 2: 0x55, 8 bits
        encode_instr(OP_SET_OUT,   0, 0x0E),  # 3: start bit (0)
        encode_instr(OP_DELAY,     0, 8),     # 4
        encode_instr(OP_SHIFT_OUT, 0, 0),     # 5: LSB-first shift onto uo_out[0]
        encode_instr(OP_DELAY,     0, 7),     # 6
        encode_instr(OP_JMP,       1, 5),     # 7: loop while bit_cnt != 0
        encode_instr(OP_SET_OUT,   0, 0x0F),  # 8: stop bit (1)
        encode_instr(OP_DELAY,     0, 9),     # 9
        encode_instr(OP_JMP,       0, 10),    # 10: halt
    ]

    await load_program(dut, uart_program)
    dut.ui_in.value = 0b0000_1100

    await ClockCycles(dut.clk, 21)  # +2 cycles for ui_in synchronizer latency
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
        encode_instr(OP_SET_OUT,   0,    0x0B),  # 0: CS_N=1, SCK=0, MOSI=1
        encode_instr(OP_SET_OUT,   0,    0x09),  # 1: Assert CS_N=0
        encode_instr(OP_LOAD_TX,   0,    0xA5),  # 2: Load 0xA5, bit_cnt=8
        encode_instr(OP_SHIFT_OUT, 16,   0),     # 3: MSB-first onto MOSI (uo_out[0])
        encode_instr(OP_DELAY,     0,    2),     # 4: Setup time
        encode_instr(OP_SET_OUT,   0x0E, 0x0C),  # 5: SCK=1, CS_N=0
        encode_instr(OP_DELAY,     0,    2),     # 6: Hold time
        encode_instr(OP_SET_OUT,   0x0E, 0x08),  # 7: SCK=0, CS_N=0
        encode_instr(OP_JMP,       1,    3),     # 8: Loop while bit_cnt != 0
        encode_instr(OP_SET_OUT,   0,    0x0B),  # 9: Deassert CS_N=1
        encode_instr(OP_JMP,       0,    10),    # 10: Halt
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
    """Verify open-drain I2C START, full 8-bit address byte (0xA6) via open-drain SHIFT_OUT, ACK release, and STOP."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    i2c_program = [
        encode_instr(OP_SET_OUT,   0,    0x00),  # 0: open-drain low drivers
        encode_instr(OP_SET_OE,    0,    0x00),  # 1: Idle (SCL=1, SDA=1)
        encode_instr(OP_DELAY,     0,    2),     # 2
        encode_instr(OP_SET_OE,    0,    0x01),  # 3: START (SCL=1, SDA falls 1->0)
        encode_instr(OP_DELAY,     0,    2),     # 4
        encode_instr(OP_SET_OE,    0,    0x03),  # 5: SCL=0, SDA=0
        encode_instr(OP_LOAD_TX,   0,    0xA6),  # 6: Load I2C byte 0xA6, bit_cnt=8
        encode_instr(OP_SHIFT_OUT, 24,   0),     # 7: MSB-first (16) + Open-drain uio_oe[0] (8) = 24
        encode_instr(OP_DELAY,     0,    1),     # 8: SDA setup before SCL rises
        encode_instr(OP_SET_OE,    0x12, 0x00),  # 9: SCL=1, preserve SDA
        encode_instr(OP_DELAY,     0,    2),     # 10: SCL high hold
        encode_instr(OP_SET_OE,    0x12, 0x02),  # 11: SCL=0, preserve SDA
        encode_instr(OP_JMP,       1,    7),     # 12: Loop 8 bits while bit_cnt != 0
        encode_instr(OP_SET_OE,    0,    0x02),  # 13: SCL=0, SDA=Z (9th clock ACK release)
        encode_instr(OP_SET_OE,    0,    0x00),  # 14: SCL=1, SDA=Z (ACK sample window)
        encode_instr(OP_DELAY,     0,    2),     # 15
        encode_instr(OP_SET_OE,    0,    0x03),  # 16: SCL=0, SDA=0
        encode_instr(OP_SET_OE,    0,    0x01),  # 17: SCL=1, SDA=0 (prepare STOP)
        encode_instr(OP_DELAY,     0,    2),     # 18
        encode_instr(OP_SET_OE,    0,    0x00),  # 19: STOP (SCL=1, SDA rises 0->1)
        encode_instr(OP_JMP,       0,    20),    # 20: Halt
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
    assert len(sampled_bits) == 9, f"Expected 8 data + 1 ACK clocks, got {len(sampled_bits)}: {sampled_bits}"
    rx_byte = 0
    for b in sampled_bits[:8]:
        rx_byte = (rx_byte << 1) | b
    assert rx_byte == 0xA6, f"I2C byte mismatch: expected 0xA6, got 0x{rx_byte:02X}"
    assert sampled_bits[8] == 1, "Expected SDA released (high) during 9th ACK clock"
    dut._log.info("PASS: Test 3 Open-drain I2C full byte 0xA6 + ACK + STOP verified")


@cocotb.test()
async def test_4_spi_full_duplex_rx_verify(dut):
    """Verify full-duplex SPI master: transmits 0x5A on MOSI while shifting in 0x3C from MISO (ui_in[4]) and checking CMP_RX."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    spi_duplex_program = [
        encode_instr(OP_SET_OUT,   0,    0x0B),  # 0: CS_N=1, SCK=0
        encode_instr(OP_SET_OUT,   0,    0x09),  # 1: CS_N=0
        encode_instr(OP_LOAD_TX,   0,    0x5A),  # 2: TX=0x5A
        encode_instr(OP_LOAD_TX,   8,    7),     # 3: SET_LOOP 7 (do-while runs 7+1 = 8 full-duplex bits)
        encode_instr(OP_SHIFT_OUT, 16,   0),     # 4: Drive MOSI MSB-first
        encode_instr(OP_DELAY,     0,    2),     # 5: Setup
        encode_instr(OP_SET_OUT,   0x0E, 0x0C),  # 6: SCK=1
        encode_instr(OP_DELAY,     0,    3),     # 7: Settling window for input synchronizer
        encode_instr(OP_SHIFT_IN,  16,   0),     # 8: Sample MISO MSB-first
        encode_instr(OP_SET_OUT,   0x0E, 0x08),  # 9: SCK=0
        encode_instr(OP_DELAY,     0,    2),     # 10: Hold before next bit
        encode_instr(OP_JMP,       2,    4),     # 11: JMP_LOOP (runs while loop_cnt != 0, then exits on 0)
        encode_instr(OP_SET_OUT,   0,    0x0B),  # 12: CS_N=1
        encode_instr(OP_WAIT_PIN,  16,   0x3C),  # 13: CMP_RX: assert err_reg if rx_sr != 0x3C
        encode_instr(OP_JMP,       0,    14),    # 14: Halt
    ]

    await load_program(dut, spi_duplex_program)

    miso_byte = 0x3C
    miso_idx = 7
    dut.ui_in.value = 0b0000_1100 | (((miso_byte >> miso_idx) & 1) << 4)

    tx_captured = 0
    bits_captured = 0
    prev_sck = 0

    for _ in range(320):
        await RisingEdge(dut.clk)
        uo = int(dut.uo_out.value)
        mosi = (uo >> 0) & 1
        cs_n = (uo >> 1) & 1
        sck  = (uo >> 2) & 1
        if cs_n == 0 and prev_sck == 0 and sck == 1 and bits_captured < 8:
            tx_captured = (tx_captured << 1) | mosi
            bits_captured += 1
        if cs_n == 0 and prev_sck == 1 and sck == 0 and miso_idx > 0:
            miso_idx -= 1
            dut.ui_in.value = 0b0000_1100 | (((miso_byte >> miso_idx) & 1) << 4)
        prev_sck = sck

    uo_final = int(dut.uo_out.value)
    err_flag = (uo_final >> 5) & 1
    assert bits_captured == 8, f"Expected 8 SPI clocks, captured {bits_captured}"
    assert tx_captured == 0x5A, f"SPI TX mismatch: expected 0x5A, got 0x{tx_captured:02X}"
    assert err_flag == 0, "CMP_RX reported mismatch on received MISO byte 0x3C"
    dut._log.info("PASS: Test 4 Full-duplex SPI TX 0x5A + RX 0x3C hardware verification passed")


@cocotb.test()
async def test_5_autonomous_uart_echo(dut):
    """Verify autonomous UART RX-to-TX echo: waits for start bit on ui_in[4], shifts in 0xC3, moves rx_sr->tx_sr, and echoes back on uo_out[0]."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    echo_program = [
        encode_instr(OP_SET_OUT,   0,  0x0F),  # 0: TX idle high
        encode_instr(OP_LOAD_TX,   0,  0x00),  # 1: Set bit_cnt = 8
        encode_instr(OP_WAIT_PIN,  0,  0),     # 2: Stall until RX (ui_in[4]) falls to 0 (start bit)
        encode_instr(OP_DELAY,     0,  12),    # 3: Exact 15-cycle offset to center of Bit 0
        encode_instr(OP_SHIFT_IN,  0,  0),     # 4: Sample RX LSB-first
        encode_instr(OP_DELAY,     0,  7),     # 5: Complete 10-cycle bit period
        encode_instr(OP_JMP,       1,  4),     # 6: Loop 8 data bits
        encode_instr(OP_DELAY,     0,  9),     # 7: Skip stop bit
        encode_instr(OP_LOAD_TX,   24, 0),     # 8: MOV_RX_TX (arg=16+8=24): tx_sr <= rx_sr, bit_cnt <= 8
        encode_instr(OP_SET_OUT,   0,  0x0E),  # 9: Drive TX start bit (0)
        encode_instr(OP_DELAY,     0,  8),     # 10
        encode_instr(OP_SHIFT_OUT, 0,  0),     # 11: Echo received byte LSB-first
        encode_instr(OP_DELAY,     0,  7),     # 12
        encode_instr(OP_JMP,       1,  11),    # 13: Loop 8 bits
        encode_instr(OP_SET_OUT,   0,  0x0F),  # 14: TX stop bit (1)
        encode_instr(OP_JMP,       0,  15),    # 15: Halt
    ]

    await load_program(dut, echo_program)
    dut.ui_in.value = 0b0001_1100  # run_en=1, RX idle high (ui_in[4]=1)
    await ClockCycles(dut.clk, 12)  # +2 cycles for synchronized run_en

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
    dut._log.info("PASS: Test 5 Autonomous UART RX->TX echo of 0xC3 verified")


@cocotb.test()
async def test_6_ws2812_pulse_width_protocol(dut):
    """Verify post-fabrication generality: emulate a timing-sensitive WS2812B-style PWM bitstream."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    ws_program = [
        encode_instr(OP_SET_OUT, 0, 0x00),  # 0: Low (clears reset idle-high state)
        encode_instr(OP_SET_OUT, 0, 0x01),  # 1: Bit 1 (8 cycles high, 4 cycles low)
        encode_instr(OP_DELAY,   0, 6),     # 2
        encode_instr(OP_SET_OUT, 0, 0x00),  # 3
        encode_instr(OP_DELAY,   0, 2),     # 4
        encode_instr(OP_SET_OUT, 0, 0x01),  # 5: Bit 0 (3 cycles high, 9 cycles low)
        encode_instr(OP_DELAY,   0, 1),     # 6
        encode_instr(OP_SET_OUT, 0, 0x00),  # 7
        encode_instr(OP_DELAY,   0, 7),     # 8
        encode_instr(OP_SET_OUT, 0, 0x01),  # 9: Bit 1 (8 cycles high, 4 cycles low)
        encode_instr(OP_DELAY,   0, 6),     # 10
        encode_instr(OP_SET_OUT, 0, 0x00),  # 11
        encode_instr(OP_DELAY,   0, 2),     # 12
        encode_instr(OP_JMP,     0, 13),    # 13: Halt
    ]

    await load_program(dut, ws_program)
    dut.ui_in.value = 0b0000_1100
    await ClockCycles(dut.clk, 4)  # +2 cycles for ui_in synchronizer latency

    high_durations = []
    cur_high = 0
    for _ in range(60):
        await RisingEdge(dut.clk)
        pin = int(dut.uo_out.value) & 1
        if pin == 1:
            cur_high += 1
        elif cur_high > 0:
            high_durations.append(cur_high)
            cur_high = 0

    assert high_durations == [8, 3, 8], f"Pulse-width timing mismatch: expected [8, 3, 8], got {high_durations}"
    dut._log.info("PASS: Test 6 Custom cycle-accurate pulse-width protocol verified")


@cocotb.test()
async def test_7_usb_low_speed_differential_and_eop(dut):
    """Verify USB Low-Speed differential D+/D- (uo_out[0]/uo_out[1]) SYNC + SE0 End-of-Packet."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    usb_program = [
        encode_instr(OP_SET_OUT,   0,  0x00),  # 0: D+=0 (J state)
        encode_instr(OP_SET_OE,    24, 0x01),  # 1: Enable hardware differential PHY (uo_out[1] = ~uo_out[0])
        encode_instr(OP_LOAD_TX,   0,  0xAA),  # 2: USB SYNC K-J-K-J-K-J-K-K pattern
        encode_instr(OP_SHIFT_OUT, 16, 0),     # 3: Shift bit onto D+/D-
        encode_instr(OP_DELAY,     0,  6),     # 4: 8-cycle USB bit period
        encode_instr(OP_JMP,       1,  3),     # 5: Loop 8 bits
        encode_instr(OP_SET_OE,    24, 0x00),  # 6: Disable differential mode for SE0
        encode_instr(OP_SET_OUT,   0,  0x00),  # 7: SE0 (D+=0, D-=0)
        encode_instr(OP_DELAY,     0,  15),    # 8: 2 bit times SE0
        encode_instr(OP_SET_OUT,   0,  0x02),  # 9: Return to J (D+=0, D-=1)
        encode_instr(OP_JMP,       0,  10),    # 10: Halt
    ]

    await load_program(dut, usb_program)
    dut.ui_in.value = 0b0000_1100

    saw_differential = False
    saw_se0 = False
    for _ in range(130):
        await RisingEdge(dut.clk)
        uo = int(dut.uo_out.value)
        dp = (uo >> 0) & 1
        dm = (uo >> 1) & 1
        if dp == 1 and dm == 0:
            saw_differential = True
        if saw_differential and dp == 0 and dm == 0:
            saw_se0 = True

    assert saw_differential, "Never observed differential K state (D+=1, D-=0)"
    assert saw_se0, "Never observed USB SE0 End-of-Packet state (D+=0, D-=0)"
    dut._log.info("PASS: Test 7 USB Low-Speed differential D+/D- & SE0 EOP verified")


@cocotb.test()
async def test_8_hardware_crc16_accelerator(dut):
    """Verify MSB-first CRC-16-CCITT (0x1021, init 0xFFFF) of 0xAA is 0xF550."""
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    # CRC-16-CCITT (poly 0x1021, init 0xFFFF), MSB-first, over 0xAA = 0xF550.
    # Read the high byte (0xF5). A marker on uo_out[2] aligns the first sample
    # to the first CRC SHIFT_OUT; subsequent bits are four clocks apart:
    # SHIFT_OUT, DELAY 1 setup, DELAY countdown, JMP_BIT.
    crc_program = [
        encode_instr(OP_LOAD_TX,   0,  0xAA),  # 0: Load 0xAA and reset CRC
        encode_instr(OP_SHIFT_OUT, 16, 0),     # 1: Shift input byte MSB-first
        encode_instr(OP_JMP,       1,  1),     # 2: Loop for all 8 input bits
        encode_instr(OP_LOAD_TX,   15, 0),     # 3: Load CRC high byte (0xF5)
        encode_instr(OP_SET_OUT,   0,  0x00),  # 4: Clear outputs before marker
        encode_instr(OP_SET_OUT,   4,  0x04),  # 5: Raise alignment marker on uo_out[2]
        encode_instr(OP_SHIFT_OUT, 16, 0),     # 6: Output CRC high byte MSB-first
        encode_instr(OP_DELAY,     0,  1),     # 7: One-cycle DELAY encoding
        encode_instr(OP_JMP,       1,  6),     # 8: Loop while CRC bit count remains
        encode_instr(OP_JMP,       0,  9),    # 9: Halt
    ]

    await load_program(dut, crc_program)
    dut.ui_in.value = 0b0000_1100
    await ClockCycles(dut.clk, 24)  # +2 cycles for ui_in synchronizer latency

    # Wait for the marker instruction, then sample immediately after the
    # following SHIFT_OUT edge and every four clocks thereafter.
    for _ in range(200):
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")
        if (int(dut.uo_out.value) & 0x04) != 0:
            break
    else:
        raise AssertionError("CRC output alignment marker was not observed")

    crc_hi = 0
    for bit_index in range(8):
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")
        crc_hi = (crc_hi << 1) | (int(dut.uo_out.value) & 0x01)
        if bit_index != 7:
            await ClockCycles(dut.clk, 3)

    assert crc_hi == 0xF5, f"Hardware CRC-16 high byte mismatch: expected 0xF5, got 0x{crc_hi:02X}"
    dut._log.info("PASS: Test 8 Hardware CRC-16-CCITT 0xAA -> 0xF550 verified (high byte 0xF5)")


@cocotb.test()
async def test_0_reset_known_outputs_no_x(dut):
    """Check defined reset values on external outputs; int() rejects X/Z values."""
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
async def test_9_delay_firmware_programmability(dut):
    """
    Load two firmware images differing only in the short DELAY immediate.
    Measure the output high pulse in clock cycles and prove the width delta
    equals the immediate delta. Absolute startup latency is not part of the
    property; both images use the same synchronized programming/run path.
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
