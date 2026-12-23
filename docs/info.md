<!-- Tiny Tapeout datasheet source. Keep this file aligned with README.md. -->

## How it works

The **TT Protocol Emulator ASIC** (`tt_um_jss08_protocol_emulator`) is a firmware-reprogrammable serial protocol engine implemented for the **IHP-SG13CMOS5L 130 nm process**, using an **8 × 4 Tiny Tapeout tile allocation**.

The design executes a custom **16-bit fixed-width ISA v3** from a **128 × 16-bit instruction memory**. A host loads instructions through a three-wire SPI programming interface (`prog_sck`, `prog_mosi`, `prog_cs_n`). The program then runs autonomously to generate output waveforms and sample external inputs.

Ordinary instructions execute in one execution step. Short `DELAY N` holds the current output state for exactly N + 1 clock cycles; the extended encoding holds for (N × 256) + 1 cycles. The physical implementation sign-off clock is **33.33 MHz (30 ns period)**. The input buses use two-stage synchronizers, so external input observations and programming edges have synchronization latency.

The configurable digital PHY provides:
- Push-pull transmit pins on `uo_out[3:0]`.
- Open-drain drive/release using active-high `uio_oe` bits (external pull-ups required).
- Complementary digital output mode where `uo_out[1] = ~uo_out[0]`.

Hardware features include CRC-16-CCITT (polynomial `0x1021`, initial value `0xFFFF`), `WAIT_PIN`, `SHIFT_IN`, `SHIFT_OUT`, `CMP_RX` and `MOV_RX_TX`. The sticky compare/error status is exposed on `uo_out[5]`; receive-complete IRQ is exposed on `uo_out[6]`.

Firmware examples in `examples/` demonstrate UART 8N1, SPI Mode 0, open-drain I2C, WS2812B-style pulse generation, USB Low-Speed differential signalling, 10BASE-T Manchester signalling and experimental 1-Wire write slots. The USB and Ethernet examples contain 60 MHz reference timing and must be retimed and waveform-verified before claiming standard line rates at the 33.33 MHz sign-off clock. Complementary outputs are logic-level signals, not integrated analog transceivers.

## How to test

### Assemble a program

```bash
python3 tools/asm.py examples/uart_echo.asm
python3 tools/asm.py examples/uart_echo.asm --format micropython
```

### RTL simulation

```bash
cd test
make clean
make -B
python3 -m cocotb_tools.check_results results.xml
```

The Cocotb suite checks the protocol examples and includes reset-state and DELAY-programmability checks.

### Gate-level simulation

Gate-level simulation requires the IHP-SG13CMOS5L standard-cell and IO models, a configured `PDK_ROOT`, and the gate-level netlist produced by the GDS flow.

```bash
cd test
make clean
GATES=yes PDK=ihp-sg13cmos5l make -B
python3 -m cocotb_tools.check_results results.xml
```

Confirm that the gate-level netlist corresponds to the revision under test, that the PDK models are found, that reset outputs contain no unresolved X/Z values, and that `results.xml` reports no failures. RTL simulation alone does not prove mapped-flop reset behaviour.

### Hardware programming

1. Assert active-low `rst_n` for at least ten clock cycles, then release it.
2. Keep `run_en=0`; pull `prog_cs_n` low.
3. Send the assembled 16-bit words MSB-first on `prog_mosi`, clocked by `prog_sck`.
4. Raise `prog_cs_n` after programming.
5. Set `run_en=1` to start execution.
6. Observe `uo_out[3:0]` and `uio`; monitor `uo_out[5]` for compare errors and `uo_out[6]` for the receive IRQ.

The programming host must provide sufficiently spaced clock transitions because the input synchronizer and internal SPI edge detector add latency.

## External hardware

- **Host programmer:** RP2350 or another suitable 3.3 V SPI-capable controller.
- **Programming signals:** `prog_sck`, `prog_mosi`, `prog_cs_n` on `ui_in[2:0]`; `run_en` on `ui_in[3]`.
- **Protocol receive inputs:** `ui_in[6:4]` are the three dedicated receive inputs; `ui_in[7]` is unused; `uio_in[0]` is the fourth receive-mux input (`rx_mux[3]`), shared with the open-drain I/O path controlled by `uio_oe[0]`.
- **I2C:** External pull-up resistors on SDA and SCL.
- **1-Wire:** External pull-up resistor on the shared data line.
- **Differential signalling:** External line driver/transceiver where required by the physical bus standard.
- **Measurement:** Logic analyzer or oscilloscope connected to `uo_out` and `uio`.

External components must meet the voltage and electrical requirements of the Tiny Tapeout demo board and attached devices. The ASIC does not integrate pull-up resistors or analog bus transceivers.

## AI Usage Disclosure

Generative AI tools assisted with documentation, design review, verification scaffolding and protocol-firmware exploration. The author is responsible for reviewing and validating the RTL, tests, firmware and implementation results. AI-generated suggestions are not treated as a substitute for reproducible verification or physical sign-off.
