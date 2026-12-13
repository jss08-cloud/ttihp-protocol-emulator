# ttihp-protocol-emulator

**Cycle-Accurate Reprogrammable Protocol Emulator ASIC (IHP 130nm CMOS5L)**  
*Entry for the Jane Street × Tiny Tapeout Protocol Emulator ASIC Competition (`TTIHP27a` / March 2027 CMOS5L Shuttle)*

[![docs](../../actions/workflows/docs.yaml/badge.svg)](../../actions/workflows/docs.yaml)
[![test](../../actions/workflows/test.yaml/badge.svg)](../../actions/workflows/test.yaml)
[![gds](../../actions/workflows/gds.yaml/badge.svg)](../../actions/workflows/gds.yaml)

## Overview
`ttihp-protocol-emulator` is a deterministic, software-reprogrammable serial protocol engine built for Tiny Tapeout on **IHP 130nm CMOS5L** (8×4 tile allocation). Instead of fixed UART/SPI/I2C peripherals, it executes a **16-bit cycle-accurate instruction set (ISA v2)** from an internal **64 × 16-bit instruction memory (`imem`)**, enabling post-fabrication synthesis and hardware verification of both standard and custom timing-critical wire protocols.

## Repository Structure
- `src/project.v` — Synthesizable Verilog RTL implementing the SPI instruction loader, 64×16-bit `imem`, dual push-pull/open-drain datapath, RX capture/comparison engine, and nested loop controller.
- `tools/asm.py` — Zero-dependency Python assembler & Tiny Tapeout RP2350 MicroPython loader generator.
- `examples/` — Ready-to-assemble firmware for UART 8N1 echo (`uart_echo.asm`), full-duplex SPI Mode 0 (`spi_master.asm`), open-drain I2C (`i2c_write.asm`), and WS2812B pulse-width modulation (`ws2812.asm`).
- `test/test.py` — Automated cocotb verification suite covering RTL and gate-level (`GL=1`) timing checks.
- `docs/info.md` — Full ISA v2 encoding reference, pinout map, bring-up guide, and AI usage disclosure.

## Quickstart: Assemble Firmware
```bash
python tools/asm.py examples/uart_echo.asm --format micropython -o load_uart.py
