## How it works

**`ttihp-protocol-emulator`** is a reprogrammable, cycle-accurate serial protocol emulator ASIC designed for the **IHP 130nm CMOS5L** process on Tiny Tapeout. Rather than hardwiring fixed-function UART, SPI, or I2C peripherals, the design implements a deterministic **64 × 16-bit instruction execution engine (ISA v2)** capable of synthesizing and verifying arbitrary synchronous, asynchronous, open-drain, and pulse-width-modulated bus protocols at single-clock-cycle resolution.

### Key Architectural Features
1. **SPI Instruction Loader (`prog_cs_n = 0`):** A 3-wire SPI slave interface with 2-stage metastability synchronizers shifts 16-bit instructions MSB-first into a 64-word internal instruction memory (`imem[0:63]`) with automatic address increment.
2. **Deterministic Cycle-Accurate Execution (`prog_cs_n = 1, run_en = 1`):** Every instruction executes in **1 clock cycle** (except `DELAY N`, which stalls for `N + 1` cycles, and `WAIT_PIN`, which stalls until a target input level is met), eliminating software interrupt jitter.
3. **Dual Push-Pull & Open-Drain Physical Layer:**
   - Dedicated push-pull outputs (`uo_out[3:0]`) with masked bit updates (`SET_OUT`) and hardware LSB/MSB shifting (`SHIFT_OUT`).
   - True open-drain emulation (`uio_out = 0`, `uio_oe` modulation via `SET_OE` and open-drain `SHIFT_OUT`) for bidirectional I2C `SDA`/`SCL` signaling without bus contention.
4. **Hardware RX Verification & Autonomous Loopback:** `SHIFT_IN` samples any of 4 selectable input channels (`ui_in[6:4]` or `uio_in[0]`), strobes a byte-ready IRQ (`uo_out[6]`), supports hardware byte comparison (`CMP_RX` flagging `uo_out[5]`), and transfers received bytes directly to the transmitter (`MOV_RX_TX`) for autonomous echo/responder protocols.

### ISA v2 Instruction Encoding (16-Bit Fixed Width)

| Bits `[15:13]` | Mnemonic | `arg [12:8]` | `imm [7:0]` | Operation & Cycle Timing |
| :--- | :--- | :--- | :--- | :--- |
| `000` | `NOP` / `DELAY` | Unused (`0`) | `N` (`0..255`) | Stall execution for `N + 1` clock cycles, then `pc <= pc + 1`. |
| `001` | `SET_OUT` | `arg[3:0]`: pin mask (`0`=all) | `[7:4]`: `uio_out[3:0]`, `[3:0]`: `uo_out[3:0]` | Update dedicated and bidirectional output registers (1 cycle). |
| `010` | `SET_OE` | `arg[4]=0`: full byte; `arg[4]=1`: low nibble mask `arg[3:0]` | `uio_oe` value | Configure bidirectional pin output enables for open-drain protocols (1 cycle). |
| `011` | `LOAD_TX` / `SET_LOOP` / `MOV_RX_TX` | `00xxx`: `LOAD_TX` (`bit_cnt = xxx` or `8`); `01000`: `SET_LOOP`; `1xxxx`: `MOV_RX_TX` (`bit_cnt = xxxx`) | Immediate byte or loop count | Load `tx_sr`, initialize outer `loop_cnt`, or copy `rx_sr -> tx_sr` (1 cycle). |
| `100` | `SHIFT_OUT` | `arg[4]`: `0`=LSB, `1`=MSB; `arg[3]`: `0`=push-pull `uo_out[0]`, `1`=open-drain `uio_oe[0]` | Unused | Output next serial bit, shift `tx_sr`, and decrement `bit_cnt` (1 cycle). |
| `101` | `SHIFT_IN` | `arg[4]`: `0`=LSB, `1`=MSB; `arg[1:0]`: RX mux pin (`0..3`) | Unused | Sample selected input pin into `rx_sr`, pulse `irq_out` when `bit_cnt == 1` (1 cycle). |
| `110` | `WAIT_PIN` / `CMP_RX` | `arg[4]=0`: wait `rx_mux[arg[1:0]] == arg[2]`; `arg[4]=1`: `CMP_RX` | Expected byte (for `CMP_RX`) | Stall until pin condition holds, or assert sticky `status_err` if `rx_sr != imm`. |
| `111` | `JMP` / `JMP_BIT` / `JMP_LOOP` | `00`: unconditional; `01`: while `bit_cnt != 0`; `10`: while `loop_cnt != 0` | Target PC (`0..63`) | Deterministic zero-overhead branch (1 cycle). |

---

## How to test

### 1. Assemble Custom Protocol Firmware (`tools/asm.py`)
Use the zero-dependency Python assembler in `tools/asm.py` to compile any `.asm` protocol program into hex words or a ready-to-run MicroPython script for the Tiny Tapeout RP2350 demo board:

```bash
python tools/asm.py examples/uart_echo.asm --format micropython -o load_uart.py
