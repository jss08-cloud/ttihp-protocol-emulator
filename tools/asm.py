#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Sivasarvesh J
# SPDX-License-Identifier: Apache-2.0
"""
ISA v3 Assembler & RP2350 MicroPython Firmware Generator
Target: ttihp-protocol-emulator (128x16-bit IMEM, IHP 130nm CMOS5L)

Usage:
  python tools/asm.py examples/uart_tx.asm
  python tools/asm.py examples/usb_ls.asm --format micropython
"""

import argparse
import re
import sys
from pathlib import Path

OPCODES = {
    "NOP":       0b000,
    "DELAY":     0b000,
    "SET_OUT":   0b001,
    "SET_OE":    0b010,
    "DIFF_MODE": 0b010,
    "LOAD_TX":   0b011,
    "SET_LOOP":  0b011,
    "LOAD_CRC":  0b011,
    "MOV_RX_TX": 0b011,
    "SHIFT_OUT": 0b100,
    "SHIFT_IN":  0b101,
    "WAIT_PIN":  0b110,
    "CMP_RX":    0b110,
    "JMP":       0b111,
    "JMP_BIT":   0b111,
    "JMP_LOOP":  0b111,
}


def parse_int(token: str) -> int:
    return int(token.strip(), 0)


def encode_instr(opcode: int, arg: int, imm: int) -> int:
    if not (0 <= opcode <= 0x7):
        raise ValueError(f"Opcode out of range: {opcode}")
    if not (0 <= arg <= 0x1F):
        raise ValueError(f"Arg out of range (0..31): {arg}")
    if not (0 <= imm <= 0xFF):
        raise ValueError(f"Immediate out of range (0..255): {imm}")
    return ((opcode & 0x7) << 13) | ((arg & 0x1F) << 8) | (imm & 0xFF)


def assemble(source_text: str) -> list[int]:
    lines = source_text.splitlines()
    labels: dict[str, int] = {}
    cleaned_lines: list[tuple[int, str]] = []

    # Pass 1: strip comments and collect label addresses
    pc = 0
    for line_no, raw in enumerate(lines, start=1):
        code = raw.split(";")[0].split("#")[0].strip()
        if not code:
            continue
        if ":" in code:
            label_part, rest = code.split(":", 1)
            label = label_part.strip()
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", label):
                raise SyntaxError(f"Line {line_no}: invalid label '{label}'")
            if label in labels:
                raise SyntaxError(f"Line {line_no}: duplicate label '{label}'")
            labels[label] = pc
            code = rest.strip()
            if not code:
                continue
        cleaned_lines.append((line_no, code))
        pc += 1

    if pc > 128:
        raise OverflowError(f"Program exceeds 128-word IMEM capacity ({pc} instructions)")

    # Pass 2: encode instructions
    machine_words: list[int] = []
    for line_no, code in cleaned_lines:
        parts = [p.strip() for p in re.split(r"[\s,]+", code, maxsplit=1)]
        mnemonic = parts[0].upper()
        operands = [op.strip() for op in parts[1].split(",")] if len(parts) > 1 and parts[1] else []

        if mnemonic not in OPCODES:
            raise SyntaxError(f"Line {line_no}: unknown mnemonic '{mnemonic}'")

        op = OPCODES[mnemonic]

        try:
            if mnemonic == "NOP":
                word = encode_instr(op, 0, 0)
            elif mnemonic == "DELAY":
                imm = parse_int(operands[0]) if len(operands) == 1 else parse_int(operands[1])
                word = encode_instr(op, 0, imm)
            elif mnemonic in ("SET_OUT", "SET_OE"):
                if len(operands) == 1:
                    word = encode_instr(op, 0, parse_int(operands[0]))
                elif len(operands) == 2:
                    word = encode_instr(op, parse_int(operands[0]), parse_int(operands[1]))
                else:
                    raise ValueError(f"{mnemonic} expects 1 or 2 operands")
            elif mnemonic == "DIFF_MODE":
                # DIFF_MODE 0 (single-ended) or 1 (differential uo_out[1] = ~uo_out[0])
                word = encode_instr(op, 0b11000, parse_int(operands[0]) & 0x01)
            elif mnemonic == "LOAD_TX":
                if len(operands) == 1:
                    word = encode_instr(op, 0, parse_int(operands[0]))
                elif len(operands) == 2:
                    word = encode_instr(op, parse_int(operands[0]) & 0x7, parse_int(operands[1]))
                else:
                    raise ValueError("LOAD_TX expects imm or bit_cnt, imm")
            elif mnemonic == "LOAD_CRC":
                # LOAD_CRC 0 (high byte) or 1 (low byte)
                sel = parse_int(operands[0]) & 0x01 if operands else 0
                word = encode_instr(op, 0b01111, sel)
            elif mnemonic == "SET_LOOP":
                word = encode_instr(op, 0x08, parse_int(operands[0]))
            elif mnemonic == "MOV_RX_TX":
                bits = parse_int(operands[0]) if operands else 8
                word = encode_instr(op, 0x10 | (bits & 0x0F), 0)
            elif mnemonic == "SHIFT_OUT":
                # Optional flags: MSB/LSB, OD/PP
                flags = {o.upper() for o in operands}
                arg = 0
                if "MSB" in flags:
                    arg |= 0x10
                if "OD" in flags or "OPEN_DRAIN" in flags:
                    arg |= 0x08
                if operands and operands[0].isdigit():
                    arg = parse_int(operands[0])
                word = encode_instr(op, arg, 0)
            elif mnemonic == "SHIFT_IN":
                # SHIFT_IN [MSB|LSB], pin_idx
                arg = 0
                for o in operands:
                    if o.upper() == "MSB":
                        arg |= 0x10
                    elif o.upper() == "LSB":
                        arg &= ~0x10
                    else:
                        arg |= parse_int(o) & 0x03
                word = encode_instr(op, arg, 0)
            elif mnemonic == "WAIT_PIN":
                # WAIT_PIN pin_idx, level
                pin_idx = parse_int(operands[0]) & 0x03
                level = (parse_int(operands[1]) & 0x01) << 2
                word = encode_instr(op, level | pin_idx, 0)
            elif mnemonic == "CMP_RX":
                word = encode_instr(op, 0x10, parse_int(operands[0]))
            elif mnemonic in ("JMP", "JMP_BIT", "JMP_LOOP"):
                mode = {"JMP": 0b00, "JMP_BIT": 0b01, "JMP_LOOP": 0b10}[mnemonic]
                if len(operands) == 2:
                    mode = parse_int(operands[0]) & 0x03
                    target_tok = operands[1]
                else:
                    target_tok = operands[0]
                target = labels[target_tok] if target_tok in labels else parse_int(target_tok)
                word = encode_instr(op, mode, target)
            else:
                raise SyntaxError(f"Unhandled mnemonic '{mnemonic}'")
        except (IndexError, ValueError) as exc:
            raise SyntaxError(f"Line {line_no} ('{code}'): {exc}") from exc

        machine_words.append(word)

    return machine_words


def format_micropython(words: list[int], name: str) -> str:
    hex_list = ", ".join(f"0x{w:04X}" for w in words)
    return f'''# Auto-generated by tools/asm.py for Tiny Tapeout RP2350 Demo Board
# Program: {name} ({len(words)} / 128 instructions)

from machine import Pin
import time

PROGRAM = [{hex_list}]

def load_and_run(program=PROGRAM):
    # Example RP2350 GPIO mapping (adjust pins for your demo board revision):
    # ui_in[0]=prog_sck, ui_in[1]=prog_mosi, ui_in[2]=prog_cs_n, ui_in[3]=run_en
    sck   = Pin(9,  Pin.OUT, value=0)
    mosi  = Pin(10, Pin.OUT, value=0)
    cs_n  = Pin(11, Pin.OUT, value=1)
    run   = Pin(12, Pin.OUT, value=0)

    # Enter SPI program mode (prog_cs_n = 0, run_en = 0)
    run.value(0)
    cs_n.value(0)
    time.sleep_us(5)

    for word in program:
        for bit in range(15, -1, -1):
            mosi.value((word >> bit) & 1)
            sck.value(1)
            sck.value(0)

    # Latch program and start cycle-accurate execution
    cs_n.value(1)
    run.value(1)
    print(f"Loaded {{len(program)}} instructions and started execution.")

if __name__ == "__main__":
    load_and_run()
'''


def main() -> int:
    parser = argparse.ArgumentParser(description="Assemble ISA v3 protocol firmware.")
    parser.add_argument("source", type=Path, help="Input .asm file")
    parser.add_argument(
        "--format",
        choices=("hex", "python", "micropython"),
        default="hex",
        help="Output format (default: hex)",
    )
    parser.add_argument("-o", "--output", type=Path, help="Optional output file path")
    args = parser.parse_args()

    source_text = args.source.read_text(encoding="utf-8")
    words = assemble(source_text)

    if args.format == "hex":
        out = "\n".join(f"0x{w:04X}" for w in words) + "\n"
    elif args.format == "python":
        out = f"PROGRAM = [{', '.join(f'0x{w:04X}' for w in words)}]\n"
    else:
        out = format_micropython(words, args.source.name)

    if args.output:
        args.output.write_text(out, encoding="utf-8")
    else:
        sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
