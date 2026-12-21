# ttihp-protocol-emulator

**Cycle-Accurate Reprogrammable Protocol Emulator ASIC (IHP 130nm CMOS5L)**  
*Entry for the Jane Street × Tiny Tapeout Protocol Emulator ASIC Competition (`ttihp27a` / March 2027 CMOS5L Shuttle)*

## Overview
`ttihp-protocol-emulator` is a deterministic, software-reprogrammable serial protocol engine built for Tiny Tapeout on **IHP 130nm CMOS5L** (8×4 tile allocation). Instead of fixed UART/SPI/I2C peripherals, it executes a 16-bit cycle-accurate instruction set (**ISA v2**) from an internal **64 × 16-bit instruction memory (`imem`)**, enabling post-fabrication synthesis and hardware verification of standard, differential, phase-encoded, and pulse-width bus protocols.

* **Sign-Off Clock:** **33.33 MHz** (`CLOCK_PERIOD = 30 ns`) for clean timing closure on IHP-SG13CMOS5L.

## Silicon Implementation Summary (`ttihp27a` / Commit `0111d39`)
| Metric | Result |
| :--- | :--- |
| **PDK / Technology** | IHP-SG13CMOS5L (130nm) |
| **Die / Macro Area** | `1724.16 µm × 710.64 µm` (~1.225 mm²) |
| **Logic Cells** | 12,591 (excluding fill and tap cells) |
| **Core Utilization** | 17.03% (plenty of routing headroom) |
| **Total Wire Length** | 1,507,083 µm (~1.51 m) |
| **Linter (`Verilator 5.054`)** | 0 errors |
| **Tiny Tapeout Precheck** | **10/10 Passed** (KLayout DRC, Pin, Boundary, Layer, Cell Name, Analog, Verilog) |

## Supported Protocol Firmware (`examples/`)
| Protocol Family | Firmware File | Signaling & Timing Highlights (33.33 MHz Sign-Off) |
| :--- | :--- | :--- |
| **USB Low-Speed (1.5 Mbps)** | `examples/usb_ls_packet.asm` | Differential D+/D- (J/K states), NRZI SYNC (`0x80`), DATA0 PID (`0xC3`), and 2-bit SE0 End-of-Packet (~22 cycles/bit @ 33.33 MHz; 40 cycles/bit @ 60 MHz). |
| **10BASE-T Ethernet** | `examples/ethernet_10baset.asm` | Differential Manchester phase encoding, preamble (`0x55`), SFD, and TP_IDL link hold (scaled from 60 MHz reference timing). |
| **Autonomous UART 8N1** | `examples/uart_echo.asm` | Start-bit edge sync (`WAIT_PIN`), mid-bit sampling, and zero-MCU `MOV_RX_TX` hardware loopback. |
| **Full-Duplex SPI Mode 0** | `examples/spi_master.asm` | Simultaneous MSB-first MOSI drive, MISO capture, and single-cycle `CMP_RX` payload verification. |
| **Open-Drain I2C Master** | `examples/i2c_write.asm` | Contention-free `uio_oe` modulation for START, 7-bit address + R/W, 9th-clock ACK release, and STOP. |
| **WS2812B Pulse-Width** | `examples/ws2812.asm` | Cycle-exact T1H/T0H asymmetric PWM timing (30 ns resolution @ 33.33 MHz). |

## Quick Start: Assemble & Verify
```bash
# 1. Assemble a protocol program into a Tiny Tapeout RP2350 MicroPython loader
python3 tools/asm.py examples/uart_echo.asm

# 2. Run the automated cocotb RTL / Gate-Level verification suite
cd test && make -B GL=1
