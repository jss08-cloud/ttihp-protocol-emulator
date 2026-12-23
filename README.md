# TT Protocol Emulator ASIC

[![GDS](https://github.com/jss08-cloud/ttihp-protocol-emulator/actions/workflows/gds.yaml/badge.svg)](https://github.com/jss08-cloud/ttihp-protocol-emulator/actions/workflows/gds.yaml)
[![Docs](https://github.com/jss08-cloud/ttihp-protocol-emulator/actions/workflows/docs.yaml/badge.svg)](https://github.com/jss08-cloud/ttihp-protocol-emulator/actions/workflows/docs.yaml)
[![Tests](https://github.com/jss08-cloud/ttihp-protocol-emulator/actions/workflows/test.yaml/badge.svg)](https://github.com/jss08-cloud/ttihp-protocol-emulator/actions/workflows/test.yaml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)

**A cycle-accurate, firmware-reprogrammable serial protocol engine.**

Jane Street × Tiny Tapeout Protocol Emulator ASIC Competition — `ttihp27a`, March 2027 IHP shuttle.

| Specification | Value |
|---|---|
| Top module | `tt_um_jss08_protocol_emulator` |
| Process / PDK | IHP-SG13CMOS5L, 130 nm |
| Allocation | 8 × 4 Tiny Tapeout tiles |
| ISA | v3, 16-bit fixed-width instructions |
| Instruction memory | 128 × 16-bit |
| Physical sign-off clock | **33.33 MHz (30 ns)** |
| Reported footprint | 1724.16 × 710.64 µm (≈1.225 mm²) |
| License | Apache-2.0 |

## Physical-design preview

*The 3D GDS viewer render will be added here once the final layout export is available.*

## 1. Architecture overview

The design executes a compact instruction stream from on-chip instruction memory. A host loads firmware through a three-wire SPI programming port; the processor then generates and samples protocol waveforms autonomously. Changing the firmware changes the protocol behaviour without changing the fabricated logic.

```text
 Host / RP2350
      |
  prog_sck, prog_mosi, prog_cs_n
      |
  2-stage input synchronizers
      |
  SPI program loader ----> 128 x 16 instruction memory
                                      |
                               ISA v3 decoder
                                      |
                                execution engine
                         +------------+------------+
                         |            |            |
                       DELAY       TX/RX shifts   CRC-16
                         |            |            |
                         +------- control/status --+
                                      |
                               configurable PHY
                                      |
                          uo_out / uio_out / uio_oe
```

### Programming and execution

- `ui_in[0]`: `prog_sck`
- `ui_in[1]`: `prog_mosi`
- `ui_in[2]`: active-low `prog_cs_n`
- `ui_in[3]`: `run_en`
- `ui_in[6:4]`: three dedicated protocol receive inputs (`proto_rx[2:0]`)
- `ui_in[7]`: unused
- `uio_in[0]`: fourth receive-mux input (`rx_mux[3]`), shared with the open-drain I/O path controlled by `uio_oe[0]`

The external input buses are passed through two flip-flop synchronization stages. The SPI loader additionally uses internal edge-detection registers. The host must therefore provide stable, sufficiently slow programming transitions; the programming interface is not a raw asynchronous SPI peripheral.

Ordinary instructions advance the program counter in one execution step. `DELAY N` holds the current output state for **N + 1 clock cycles** in short mode. The extended encoding uses `arg[0]=1` and holds for `(N × 256) + 1` cycles.

### PHY modes

- **Push-pull:** four transmit pins on `uo_out[3:0]`.
- **Open-drain:** active-high output-enable bits in `uio_oe`; a 1 drives low and a 0 releases the line. External pull-ups are required.
- **Complementary output:** `DIFF_MODE 1` makes `uo_out[1] = ~uo_out[0]`. This is a digital complementary pair, not an integrated USB/Ethernet transceiver.

### Hardware features

- CRC-16-CCITT, polynomial `0x1021`, initial value `0xFFFF`.
- `WAIT_PIN`, `SHIFT_IN`, `SHIFT_OUT`, `CMP_RX`, and `MOV_RX_TX`.
- `status_err` on `uo_out[5]`.
- Receive-complete `irq_out` on `uo_out[6]`.

## 2. ISA v3 encoding

Every instruction is 16 bits:

```text
 15           13 12                 8 7                 0
+---------------+-------------------+-------------------+
| OPCODE [2:0]  | ARG [4:0]          | IMM [7:0]         |
+---------------+-------------------+-------------------+
```

| Opcode | Mnemonic | ARG interpretation | IMM interpretation / operation |
|---|---|---|---|
| `000` | `NOP` / `DELAY` | `arg[0]=0`: short; `arg[0]=1`: extended | `N`; short delay = N+1 cycles; extended = N×256+1 cycles |
| `001` | `SET_OUT` | `arg[3:0]` is TX pin mask; zero means update all | `imm[3:0]` supplies TX values; `imm[7:4]` updates auxiliary `io_out_reg[3:0]` |
| `010` | `SET_OE` / `DIFF_MODE` | `arg=24`: differential mode; `arg[4]=0`: full OE; `arg[4]=1`: masked low-nibble OE | `imm[0]` selects differential mode; otherwise supplies OE data |
| `011` | `LOAD_TX` / `SET_LOOP` / `LOAD_CRC` / `MOV_RX_TX` | `arg=15`: load CRC byte; `arg[4]=1`: RX-to-TX; `arg[3]=1`: loop count; otherwise TX load | Data, loop count, CRC byte select, or RX-to-TX bit count |
| `100` | `SHIFT_OUT` | `arg[4]`: MSB-first; `arg[3]`: open-drain instead of push-pull | Unused; shifts one bit and updates CRC |
| `101` | `SHIFT_IN` | `arg[4]`: MSB-first; `arg[1:0]`: receive mux select | Unused; samples one bit and updates CRC |
| `110` | `WAIT_PIN` / `CMP_RX` | `arg[4]=0`: wait; `arg[4]=1`: compare; `arg[2]`: wait level; `arg[1:0]`: pin select | Expected byte for `CMP_RX` |
| `111` | `JMP` / `JMP_BIT` / `JMP_LOOP` | `00`: unconditional; `01`: while bit count nonzero; `10`: while loop count nonzero | Target instruction address (valid imem range 0–127) |

### Instruction semantics

1. **NOP / DELAY:** `NOP` encodes opcode `000`, ARG 0, IMM 0. Short delay uses `arg[0]=0`; extended delay uses `arg[0]=1`. The current assembler's one-operand `DELAY N` form emits short delay.
2. **SET_OUT:** A zero low-nibble mask replaces all four TX pins; a nonzero mask updates selected TX pins. The upper immediate nibble is written to the auxiliary output register.
3. **SET_OE:** `arg=5'b11000` sets `diff_mode=imm[0]`. Otherwise ARG bit 4 selects full eight-bit OE replacement or masked low-nibble update.
4. **LOAD_TX family:** `LOAD_TX data` loads the TX shift register and resets CRC to `0xFFFF`. `SET_LOOP N` loads the four-bit loop counter. `LOAD_CRC 0/1` selects CRC high/low byte. `MOV_RX_TX N` copies the receive shift register to TX and loads the bit count.
5. **SHIFT_OUT:** Shifts one bit to `uo_out[0]`, or in open-drain mode controls `uio_oe[0]`; updates CRC and decrements a nonzero bit counter.
6. **SHIFT_IN:** Samples the selected receive mux input, updates CRC, shifts the sample into `rx_sr`, and pulses the receive IRQ when the configured final bit is sampled.
7. **WAIT_PIN / CMP_RX:** WAIT stalls until the selected synchronized input equals the requested level. CMP sets the sticky error flag if `rx_sr != IMM`.
8. **JMP family:** Conditional branches use the bit counter or loop counter. `JMP_LOOP` decrements a nonzero loop counter before branching.

## 3. Protocol firmware

Firmware examples are in `examples/`.

| Protocol | Example | Notes |
|---|---|---|
| UART 8N1 | `uart_echo.asm` | Receive and echo demonstration; firmware uses a ten-clock bit schedule. |
| SPI Mode 0 | `spi_master.asm` | MSB-first MOSI, MISO sampling and `CMP_RX`. |
| I2C | `i2c_write.asm` | Open-drain address write, ACK-slot release and STOP. It does not validate a slave ACK. |
| WS2812B-style | `ws2812.asm` | Demonstrates programmable asymmetric pulse widths; calibrate for the LED revision and clock. |
| USB Low-Speed | `usb_ls_packet.asm` | Differential J/K/SE0 demonstration. Existing comments use a 60 MHz reference schedule; retiming and waveform validation are required at 33.33 MHz. |
| 10BASE-T | `ethernet_10baset.asm` | Manchester/differential waveform demonstration. Existing comments use a 60 MHz reference schedule; this is not a verified 10 Mbps sign-off claim. |
| 1-Wire write slots | `onewire_write.asm` | Additional experimental open-drain write-0/write-1 example; validate the measured waveform on the target board. |

### Clock-rate honesty

- **Physical sign-off:** 33.33 MHz (`CLOCK_PERIOD = 30 ns`).
- **RTL testbench reference:** 50 MHz (20 ns period).
- **USB and Ethernet source comments:** 60 MHz reference timing.

These clocks are not interchangeable. The USB and Ethernet examples must be retimed and independently verified before claiming standard-compliant line rates at the physical sign-off clock.

## 4. Silicon implementation and cell usage

Reported implementation results for the stated 8×4 IHP-SG13CMOS5L design:

| Metric | Reported result |
|---|---:|
| Logic cells, excluding decap/fill | 12,591 |
| Decap/fill cells (excluded above) | 82,434 |
| Core utilization | 17.030% |
| Total wire length | 1,507,083 µm (≈1.51 m) |
| Physical footprint | 1724.16 × 710.64 µm (≈1.225 mm²) |
| Sign-off clock period | 30 ns (33.33 MHz) |
| Verilator | 5.054; 0 errors; 0.014 s reported wall time |
| Tiny Tapeout precheck | 10/10 passed in the reported run |

### Standard-cell breakdown

| Cell category | Count |
|---|---:|
| Buffers (`buf`) | 2,633 |
| Delay cells (`dlygate4sd3`) | 2,257 |
| Flip-flops (`dfrbpq`) | 2,180 |
| Multiplexers (`mux2` / `mux4`) | 2,179 |
| Complex combinational logic | 1,337 |
| NAND | 961 |
| NOR / XNOR | 636 |
| Inverters | 159 |
| AND | 149 |
| OR / XOR | 100 |
| **Total logic cells** | **12,591** |

The 2,180 flip-flops comprise **2,048 instruction-memory bits** (128 × 16) plus approximately **132 control/datapath flip-flops**. The instruction memory is mapped to registers rather than a dedicated SRAM macro. The synthesis message `Replacing memory \\imem with list of registers` is expected for this implementation.

The precheck result is a reported result, not a claim that every future commit has passed. Re-run GDS, precheck and gate-level checks on the exact final submission commit.

## 5. How to test and bring up

### Assemble firmware

```bash
python3 tools/asm.py examples/uart_echo.asm
python3 tools/asm.py examples/uart_echo.asm --format python
python3 tools/asm.py examples/uart_echo.asm --format micropython
```

### RTL simulation

```bash
cd test
make clean
make -B
python3 -m cocotb_tools.check_results results.xml
```

### Gate-level simulation

The gate-level Makefile path is selected by `GATES=yes`. It requires the IHP-SG13CMOS5L PDK models, `PDK_ROOT`, and the gate-level netlist generated by the GDS flow.

```bash
cd test
make clean
GATES=yes PDK=ihp-sg13cmos5l make -B
python3 -m cocotb_tools.check_results results.xml
```

Check that the netlist belongs to the exact revision being tested, all required standard-cell/IO/UDP models are present, reset tests pass without unresolved output values, and `results.xml` reports zero failures. The GDS workflow also has a gate-level test job.

### Hardware bring-up

1. Assert active-low `rst_n` for at least ten clock cycles.
2. Release reset with `run_en=0` and `prog_cs_n=1`.
3. Pull `prog_cs_n` low.
4. Send each 16-bit instruction MSB-first using `prog_mosi` and `prog_sck`; keep the clock transitions sufficiently spaced for the input synchronizer and internal edge detector.
5. Return `prog_cs_n` high.
6. Set `run_en` high.
7. Observe `uo_out[3:0]` and `uio`; monitor `uo_out[5]` for sticky compare errors and `uo_out[6]` for the receive IRQ.

## 6. Known limits

| Limit | Practical consequence |
|---|---|
| 128 × 16 instruction memory | Up to 128 instruction words per loaded program. |
| Register-based instruction memory | Uses 2,048 flip-flops; no SRAM macro is used. |
| Synchronous execution clock | No integrated PLL or autonomous baud-rate generator; timing is instruction/clock derived. |
| Two-stage input synchronizers | External input observations have synchronization latency; asynchronous edges are not captured with zero latency. |
| SPI loader edge detection | Host must meet setup/hold and minimum pulse-spacing requirements. |
| Four-input receive mux | One selected receive input is sampled per `SHIFT_IN`; this is not a multi-lane receiver. |
| CRC accelerator | CRC-16-CCITT only; no hardware Ethernet CRC-32/FCS accelerator. |
| Differential mode | Complementary digital pins only; external physical transceiver/line driver may be needed. |
| Open-drain mode | External pull-ups are required. |
| I2C example | Releases the ACK slot but does not sample/validate ACK/NACK or implement clock stretching. |
| Protocol firmware | Examples are demonstrations; standards compliance requires clock-specific waveform and electrical validation. |
| Reset and power-up | Apply `rst_n`; do not assume ASIC flip-flops power up to zero. |
| Program retention | Reload firmware after power loss; no nonvolatile program storage is implemented. |

## 7. AI usage disclosure

Generative AI tools assisted with technical documentation, design review, verification scaffolding and protocol-firmware exploration. The project author is responsible for the architecture, RTL, assembler, firmware, verification and final implementation. AI-generated suggestions are treated as proposals and must be checked against the source RTL, reproducible simulations, gate-level results and physical-design reports. AI assistance is not a substitute for engineering validation.

## Author and repository

**Sivasarvesh J** · [GitHub repository](https://github.com/jss08-cloud/ttihp-protocol-emulator)

Jane Street × Tiny Tapeout Protocol Emulator ASIC Competition — `ttihp27a`.
