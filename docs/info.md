<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the software reasonably expects to attach them to either the bio or life package.

-->

## How it works

This project is a **Cycle-Accurate Reprogrammable Protocol Emulator ASIC** built on IHP 130nm CMOS5L (`8x4` tiles, 50 MHz system clock). Rather than hardcoding fixed peripherals, it implements a programmable 16-bit micro-sequencer backed by a **32 x 16-bit instruction memory (`imem`)** and an **SPI Program Loader** so new serial protocols can be uploaded after silicon fabrication.

### Architecture Overview
1. **SPI Program Loader (`ui_in[2:0]`):** When `prog_cs_n` (`ui_in[2]`) is pulled low, 16-bit instructions are shifted in MSB-first via `prog_sck` (`ui_in[0]`) and `prog_mosi` (`ui_in[1]`) and written sequentially into `imem[0..31]`.
2. **Protocol Sequencer Engine:** When `prog_cs_n` is high and `run_en` (`ui_in[3]`) is asserted, the 5-bit Program Counter (`pc`) fetches one 16-bit word per cycle (`[15:13]` opcode, `[12:8]` argument, `[7:0]` immediate) and executes deterministic pin operations, shift-register transfers, cycle-exact delays, and conditional loops.
3. **Open-Drain & Bidirectional Pin Control (`uio[7:0]`):** Dedicated `SET_OE` instructions dynamically switch bidirectional pin direction enables (`uio_oe`), allowing true open-drain signaling for protocols like I2C alongside push-pull protocols like UART and SPI.

### Instruction Set Summary (`16-bit`)

| Opcode | Mnemonic | Description |
| :--- | :--- | :--- |
| `000` | `DELAY` | Stall execution for `imm[7:0] + 1` clock cycles for exact baud/bit timing |
| `001` | `SET_OUT` | Drive `uo_out[3:0] = imm[3:0]` and `uio_out[3:0] = imm[7:4]` |
| `010` | `SET_OE` | Set bidirectional output enables `uio_oe[7:0] = imm[7:0]` |
| `011` | `LOAD_TX` | Load transmit shift register `tx_sr = imm[7:0]` and loop counter `bit_cnt = arg[3:0]` |
| `100` | `SHIFT_OUT` | Shift 1 bit (LSB-first if `arg[4]=0`, MSB-first if `arg[4]=1`) onto `uo_out[0]` and decrement `bit_cnt` |
| `101` | `SHIFT_IN` | Sample selected input pin into `rx_sr` and decrement `bit_cnt` |
| `110` | `WAIT_PIN` | Stall `pc` until selected input pin matches `arg[2]` |
| `111` | `JMP` | Jump to `imm[4:0]` unconditionally (`arg[0]=0`) or while `bit_cnt != 0` (`arg[0]=1`) |

## How to test

1. **Reset the ASIC:** Hold `rst_n` low for at least 10 clock cycles with `prog_cs_n` (`ui_in[2]`) high and `run_en` (`ui_in[3]`) low, then release `rst_n`.
2. **Load a Protocol Micro-Program:** Pull `prog_cs_n` (`ui_in[2]`) low and clock 16-bit instruction words MSB-first into `prog_mosi` (`ui_in[1]`) on rising edges of `prog_sck` (`ui_in[0]`). Raise `prog_cs_n` high once all words are loaded.
3. **Execute & Observe:** Set `run_en` (`ui_in[3]`) high. Verify `status_busy` (`uo_out[4]`) asserts high and observe the generated serial waveform on `uo_out[3:0]` (or bidirectional `uio[7:0]`). Automated cocotb tests in `test/test.py` verify SPI program loading and cycle-accurate UART 8N1 transmission.

## External hardware

No external analog components are required; the design interfaces directly with the Tiny Tapeout RP2350 demo board (which acts as the SPI microcode loader and logic analyzer) or standard UART/SPI/I2C target devices.
