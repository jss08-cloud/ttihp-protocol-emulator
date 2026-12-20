<!---
This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be
smaller than 512 kb, and one of the supported formats (png, jpg, jpeg, gif, svg, bmp).
-->

## How it works

**Reprogrammable Protocol Emulator ASIC (`tt_um_jss08_protocol_emulator`)** is a cycle-accurate, software-defined physical-layer (PHY) protocol engine built for the **IHP SG13G2 130nm CMOS5L** process across an **8×4 Tiny Tapeout tile allocation**.

Rather than hardwiring fixed UART, SPI, or I2C peripherals—or relying on a general-purpose microcontroller whose interrupt latency and multi-cycle branches introduce timing jitter—this chip implements a **deterministic single-cycle 16-bit VLIW/bit-stream instruction engine (ISA v3)** paired with dedicated hardware protocol accelerators:

1. **128 × 16-bit On-Chip Instruction Memory (`imem`):** Loaded serially at boot or runtime via a 3-wire SPI configuration port (`prog_sck`, `prog_mosi`, `prog_cs_n`), storing up to 128 instructions so complete multi-packet USB frames, 10BASE-T Ethernet preambles + payloads, and multi-device I2C transactions execute autonomously without host intervention.
2. **Zero-Jitter Cycle-Accurate Execution:** Every instruction executes in **1 clock cycle** (`20 ns` at 50 MHz, `16.7 ns` at 60 MHz), and `DELAY` stalls for an exact `imm + 1` cycles—enabling sub-20 ns edge placement for protocols like WS2812B LEDs, 1-Wire, and USB Low-Speed (`1.5 Mbps`).
3. **Triple-Mode Configurable PHY:**
   - **Push-Pull Mode (`uo_out[3:0]`):** High-speed SPI Mode 0–3, UART, and Manchester encoding.
   - **Open-Drain Mode (`uio_oe[0]`):** True high-Z / pull-low bus driving for I2C `START`, `ACK`, clock-stretching, and `STOP` conditions without bus contention.
   - **Hardware Differential Mode (`diff_mode`):** Complementary `uo_out[1] = ~uo_out[0]` (`D+`/`D-` or `TX+`/`TX-`) with zero inter-pin skew for USB Low-Speed and 10BASE-T Ethernet.
4. **Hardware CRC-16-CCITT (`0x1021`) Engine & Autonomous RX-to-TX Loopback:** Computes a 16-bit CRC in hardware on every `SHIFT_OUT` / `SHIFT_IN` bit (`LOAD_CRC` shifts out the checksum directly), while `WAIT_PIN`, `CMP_RX`, and `MOV_RX_TX` enable autonomous packet reception, hardware error flagging (`status_err`), and deterministic reply framing.

### ISA v3 Instruction Encoding (`16-bit Fixed Width`)

| Opcode (`[15:13]`) | Mnemonic | `arg[12:8]` | `imm[7:0]` | Cycle-Accurate Operation |
| :--- | :--- | :--- | :--- | :--- |
| `000` | `DELAY` | `00000` | `N` | Hold current pin states for exactly `N + 1` clock cycles |
| `001` | `SET_OUT` | `mask[3:0]` | `{uio[3:0], tx[3:0]}` | Masked or full update of `uo_out[3:0]` and `uio_out[3:0]` |
| `010` | `SET_OE` | `11000` / `mode` | `oe_mask` | `arg=24`: set `diff_mode=imm[0]`; `arg[4]=0`: set `uio_oe[7:0]`; `arg[4]=1`: masked `uio_oe[3:0]` |
| `011` | `LOAD_TX` | `0` / `8` / `15` / `16+n` | `data` | `0`: load `tx_sr` & reset CRC-16; `8`: set `loop_cnt`; `15`: load CRC-16 byte; `16+n`: `MOV_RX_TX` |
| `100` | `SHIFT_OUT` | `{msb, od, 000}` | `0` | Shift 1 bit (`msb=1` MSB-first) to `uo_out[0]` (`od=0`) or open-drain `uio_oe[0]` (`od=1`); update CRC-16 |
| `101` | `SHIFT_IN` | `{msb, 00, sel[1:0]}` | `0` | Sample selected RX pin into `rx_sr`, update CRC-16, pulse `irq_out` on final bit |
| `110` | `WAIT_PIN` / `CMP_RX` | `{cmp, 0, lvl, sel[1:0]}` | `expected` | `cmp=0`: stall until `rx_mux[sel] == lvl`; `cmp=1`: assert `status_err` if `rx_sr != expected` |
| `111` | `JMP` | `cond[1:0]` | `addr[7:0]` | `00`: unconditional; `01`: while `bit_cnt != 0`; `10`: do-while `loop_cnt != 0` |

### Supported Protocols & Post-Fabrication Extensibility

| Protocol | Line Rate / Timing | PHY Mode | Hardware Features Used |
| :--- | :--- | :--- | :--- |
| **USB Low-Speed** | 1.5 Mbps (`8` cycles/bit @ 12 MHz, ~`33` cycles/bit @ 50 MHz) | Differential `D+`/`D-` + `SE0` | Hardware `diff_mode`, MSB `SHIFT_OUT`, `SE0` EOP |
| **10BASE-T Ethernet** | 10 Mbps Manchester (`5` cycles/bit @ 50 MHz) | Differential `TX+`/`TX-` | Hardware `diff_mode` + CRC-16 framing (or software-assisted CRC-32) |
| **UART (8N1)** | Configurable (e.g., 115.2 kbps – 5 Mbps) | Push-Pull `TX` / `RX` | `WAIT_PIN` start-bit sync + `MOV_RX_TX` hardware echo |
| **SPI Master (Mode 0–3)** | Up to 12.5 Mbps full-duplex | Push-Pull `MOSI`, `SCK`, `CS_N` | Simultaneous `SHIFT_OUT` + `SHIFT_IN` + `CMP_RX` |
| **I2C Master** | 100 kHz – 1 MHz Fast-Mode+ | Open-Drain `SDA`, `SCL` | High-Z `uio_oe` `START`, 9th-clock `ACK` release, `STOP` |
| **WS2812B / Custom PWM** | 800 kbps (`400 ns` / `850 ns` pulses) | Push-Pull single-wire | Single-cycle `DELAY` edge synthesis (post-tapeout firmware) |

## How to test

1. **Reset & Program Mode:** Assert `rst_n = 0` for 10 cycles, then bring `rst_n = 1` with `prog_cs_n = 1` and `run_en = 0`.
2. **Load Firmware over SPI:** Pull `prog_cs_n = 0` (`ui_in[2] = 0`) and clock up to 128 16-bit instructions MSB-first on `prog_mosi` (`ui_in[1]`) using `prog_sck` (`ui_in[0]`). Use `python3 tools/asm.py examples/<protocol>.asm` to assemble human-readable assembly into hex/binary images, or stream directly from an RP2350 microcontroller using `tools/rp2350_loader.py`.
3. **Execute & Observe:** Raise `prog_cs_n = 1` and set `run_en = 1` (`ui_in[3] = 1`). Monitor protocol waveforms on `uo_out[3:0]` / `uio[1:0]`, packet-ready strobes on `irq_out` (`uo_out[6]`), and hardware `CMP_RX` verification status on `status_err` (`uo_out[5]`).
4. **Automated Cocotb Suite:** Run `make -B` inside `test/` to execute all 8 self-checking verification tests covering UART 8N1 TX, SPI Mode 0, Open-Drain I2C byte + ACK + STOP, Full-Duplex SPI with `CMP_RX`, Autonomous UART RX-to-TX echo, WS2812B cycle-accurate PWM, USB Low-Speed differential D+/D- + SE0 EOP, and the Hardware CRC-16-CCITT accelerator.

## External hardware

- **Host Controller (Optional for Silicon Bring-Up):** Raspberry Pi RP2350 (Tiny Tapeout demo board) or any 3.3V SPI master connected to `ui_in[3:0]` to load instruction streams at runtime.
- **I2C Pull-Ups (For Open-Drain I2C):** External 4.7 kΩ pull-up resistors on `uio[0]` (SDA) and `uio[1]` (SCL) to 3.3V.
- **Verification / Measurement:** Logic analyzer or oscilloscope on `uo_out[7:0]` and `uio[1:0]`.

## AI Usage Disclosure

Generative AI tools were used during development to assist with refining Verilog ISA control-path structure, generating cocotb testbench assertions, and structuring technical documentation. All architectural specifications, instruction encodings, RTL verification, and protocol firmware examples were authored, reviewed, and validated by the author.
