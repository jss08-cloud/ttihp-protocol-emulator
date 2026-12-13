# ttihp-protocol-emulator

**Cycle-Accurate Reprogrammable Protocol Emulator ASIC (IHP 130nm CMOS5L)**  
*Entry for the Jane Street × Tiny Tapeout Protocol Emulator ASIC Competition (`TTIHP27a` / March 2027 CMOS5L Shuttle)*

[![docs](../../actions/workflows/docs.yaml/badge.svg)](../../actions/workflows/docs.yaml)
[![test](../../actions/workflows/test.yaml/badge.svg)](../../actions/workflows/test.yaml)
[![gds](../../actions/workflows/gds.yaml/badge.svg)](../../actions/workflows/gds.yaml)

## Overview
`ttihp-protocol-emulator` is a deterministic, software-reprogrammable serial protocol engine built for Tiny Tapeout on **IHP 130nm CMOS5L** (8×4 tile allocation). Instead of fixed UART/SPI/I2C peripherals, it executes a **16-bit cycle-accurate instruction set (ISA v2)** from an internal **64 × 16-bit instruction memory (`imem`)**, enabling post-fabrication synthesis and hardware verification of standard, differential, phase-encoded, and pulse-width bus protocols.

## Supported Protocol Firmware (`examples/`)
| Protocol Family | Firmware File | Signaling & Timing Highlights |
| :--- | :--- | :--- |
| **USB Low-Speed (1.5 Mbps)** | `examples/usb_ls_packet.asm` | Differential `D+`/`D-` (`J`/`K` states), NRZI `SYNC` (`0x80`), `DATA0` PID (`0xC3`), and 2-bit `SE0` End-of-Packet (`40 cycles/bit` @ 60 MHz). |
| **10BASE-T Ethernet (10 Mbps)** | `examples/ethernet_10baset.asm` | Differential Manchester phase encoding (`3 cycles/half-bit` @ 60 MHz), preamble (`0x55`), SFD, and `TP_IDL` link hold. |
| **Autonomous UART 8N1** | `examples/uart_echo.asm` | Start-bit edge sync (`WAIT_PIN`), mid-bit sampling, and zero-MCU `MOV_RX_TX` hardware loopback. |
| **Full-Duplex SPI Mode 0** | `examples/spi_master.asm` | Simultaneous MSB-first `MOSI` drive, `MISO` capture, and single-cycle `CMP_RX` payload verification. |
| **Open-Drain I2C Master** | `examples/i2c_write.asm` | Contention-free `uio_oe` modulation for `START`, 7-bit address + R/W, 9th-clock `ACK` release, and `STOP`. |
| **WS2812B Pulse-Width** | `examples/ws2812.asm` | Sub-50 ns cycle-exact `T1H`/`T0H` asymmetric PWM timing. |

## Repository Structure
- `src/project.v` — Synthesizable Verilog RTL implementing the SPI instruction loader, 64×16-bit `imem`, dual push-pull/open-drain datapath, RX capture/comparison engine, and nested loop controller.
- `tools/asm.py` — Zero-dependency Python assembler & Tiny Tapeout RP2350 MicroPython loader generator.
- `examples/` — Six ready-to-assemble `.asm` protocol programs spanning standard and high-speed differential buses.
- `test/test.py` — Automated cocotb verification suite covering RTL and gate-level (`GL=1`) timing checks.
- `docs/info.md` — Full ISA v2 encoding reference, pinout map, bring-up guide, and AI usage disclosure.

## Quickstart: Assemble Firmware
```bash
python tools/asm.py examples/usb_ls_packet.asm --format micropython -o load_usb.py
