/*
- Copyright (c) 2026 Sivasarvesh J
- SPDX-License-Identifier: Apache-2.0
 *
- Reprogrammable Cycle-Accurate Protocol Emulator ASIC (IHP 130nm, 8x4 Tiles)
- ISA v3.1: 128x16 IMEM, 16-bit Delay (1x/256x), Push-Pull/Open-Drain/Differential PHY, Hardware CRC-16, RX Echo
 */

`default_nettype none

module tt_um_jss08_protocol_emulator (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when powered
    input  wire       clk,      // system clock (50 MHz)
    input  wire       rst_n     // active-low reset
);

  // Two-flop synchronizers for asynchronous external input buses.
  reg [7:0] ui_sync1, ui_sync2;
  reg [7:0] uio_sync1, uio_sync2;

  // Pin assignments use only synchronized inputs.
  wire       prog_sck  = ui_sync2[0];
  wire       prog_mosi = ui_sync2[1];
  wire       prog_cs_n = ui_sync2[2];
  wire       run_en    = ui_sync2[3];
  wire [3:0] proto_rx  = ui_sync2[7:4];

  // Instruction Memory: 128 x 16-bit words (2,048 FFs for clean 8x4 OpenROAD routing)
  reg [15:0] imem [0:127];

  // SPI Program Loader synchronizers & shift register
  reg [2:0]  sck_sync;
  reg [2:0]  cs_sync;
  reg [1:0]  mosi_sync;
  reg [14:0] prog_sr;
  reg [3:0]  prog_bit_cnt;
  reg [6:0]  prog_wr_addr;

  wire sck_rise = (sck_sync[2:1] == 2'b01);
  wire cs_fall  = (cs_sync[2:1]  == 2'b10);
  wire cs_low   = !cs_sync[1];

  // Execution Engine state
  reg [7:0]  pc;
  reg [15:0] delay_cnt;
  reg [7:0]  tx_sr;
  reg [7:0]  rx_sr;
  reg [15:0] crc16_reg;
  reg [3:0]  bit_cnt;
  reg [3:0]  loop_cnt;
  reg [3:0]  tx_pins;
  reg [7:0]  io_out_reg;
  reg [7:0]  io_oe_reg;
  reg        diff_mode;
  reg        irq_reg;
  reg        err_reg;

  // Decode current instruction
  wire [15:0] instr  = imem[pc[6:0]];
  wire [2:0]  opcode = instr[15:13];
  wire [4:0]  arg    = instr[12:8];
  wire [7:0]  imm    = instr[7:0];

  wire [3:0]  rx_mux  = {uio_sync2[0], proto_rx[2:0]};
  wire        sel_pin = rx_mux[arg[1:0]];
  wire        tx_bit  = arg[4] ? tx_sr[7] : tx_sr[0];

  // Next CRC-16-CCITT (poly 0x1021) values for TX and RX bits
  wire [15:0] crc16_next_tx = {crc16_reg[14:0], 1'b0} ^ ((crc16_reg[15] ^ tx_bit)  ? 16'h1021 : 16'h0000);
  wire [15:0] crc16_next_rx = {crc16_reg[14:0], 1'b0} ^ ((crc16_reg[15] ^ sel_pin) ? 16'h1021 : 16'h0000);

  integer i;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      ui_sync1     <= 8'h00;
      ui_sync2     <= 8'h00;
      uio_sync1    <= 8'h00;
      uio_sync2    <= 8'h00;
      sck_sync     <= 3'b000;
      cs_sync      <= 3'b111;
      mosi_sync    <= 2'b00;
      prog_sr      <= 15'h0000;
      prog_bit_cnt <= 4'd0;
      prog_wr_addr <= 7'd0;

      pc           <= 8'd0;
      delay_cnt    <= 16'd0;
      tx_sr        <= 8'h00;
      rx_sr        <= 8'h00;
      crc16_reg    <= 16'hFFFF;
      bit_cnt      <= 4'd0;
      loop_cnt     <= 4'd0;
      tx_pins      <= 4'b1111; // Idle high for UART/SPI CS
      io_out_reg   <= 8'h00;
      io_oe_reg    <= 8'h00;
      diff_mode    <= 1'b0;
      irq_reg      <= 1'b0;
      err_reg      <= 1'b0;

      for (i = 0; i < 128; i = i + 1) begin
        imem[i] <= 16'h0000;
      end
    end else begin
      // Two consecutive clock stages isolate asynchronous input pins.
      ui_sync1  <= ui_in;
      ui_sync2  <= ui_sync1;
      uio_sync1 <= uio_in;
      uio_sync2 <= uio_sync1;

      // Synchronize async SPI loader inputs
      sck_sync  <= {sck_sync[1:0], prog_sck};
      cs_sync   <= {cs_sync[1:0], prog_cs_n};
      mosi_sync <= {mosi_sync[0], prog_mosi};

      if (cs_fall) begin
        prog_bit_cnt <= 4'd0;
        prog_wr_addr <= 7'd0;
      end

      // Program Mode (prog_cs_n == 0)
      if (cs_low) begin
        pc        <= 8'd0;
        delay_cnt <= 16'd0;
        crc16_reg <= 16'hFFFF;
        diff_mode <= 1'b0;
        irq_reg   <= 1'b0;
        err_reg   <= 1'b0;
        if (sck_rise) begin
          if (prog_bit_cnt == 4'd15) begin
            imem[prog_wr_addr] <= {prog_sr, mosi_sync[1]};
            prog_wr_addr       <= prog_wr_addr + 7'd1;
            prog_bit_cnt       <= 4'd0;
          end else begin
            prog_sr      <= {prog_sr[13:0], mosi_sync[1]};
            prog_bit_cnt <= prog_bit_cnt + 4'd1;
          end
        end
      end else if (run_en) begin
        // Execution Mode (prog_cs_n == 1 && run_en == 1)
        if (delay_cnt != 16'd0) begin
          delay_cnt <= delay_cnt - 16'd1;
        end else begin
          case (opcode)
            3'b000: begin // NOP / DELAY (arg[0]=0: imm+1 cycles; arg[0]=1: (imm*256)+1 cycles)
              delay_cnt <= arg[0] ? {imm, 8'h00} : {8'h00, imm};
              pc        <= pc + 8'd1;
            end

            3'b001: begin // SET_OUT (arg[3:0] = pin mask for tx_pins; 0000 = update all)
              if (arg[3:0] == 4'b0000) begin
                tx_pins <= imm[3:0];
              end else begin
                tx_pins <= (tx_pins & ~arg[3:0]) | (imm[3:0] & arg[3:0]);
              end
              io_out_reg[3:0] <= imm[7:4];
              pc              <= pc + 8'd1;
            end

            3'b010: begin // SET_OE / PHY_CFG (arg=5'b11000: set diff_mode=imm[0]; arg[4]=0: all 8 OE; arg[4]=1: masked low nibble)
              if (arg == 5'b11000) begin
                diff_mode <= imm[0];
              end else if (!arg[4]) begin
                io_oe_reg <= imm;
              end else begin
                io_oe_reg[3:0] <= (io_oe_reg[3:0] & ~arg[3:0]) | (imm[3:0] & arg[3:0]);
              end
              pc <= pc + 8'd1;
            end

            3'b011: begin // LOAD_TX / MOV_RX_TX / SET_LOOP / LOAD_CRC
              if (arg == 5'b01111) begin
                // LOAD_CRC: load CRC-16 byte into tx_sr (imm[0]=0 -> high byte, imm[0]=1 -> low byte)
                tx_sr   <= imm[0] ? crc16_reg[7:0] : crc16_reg[15:8];
                bit_cnt <= 4'd8;
              end else if (arg[4]) begin
                // MOV_RX_TX: copy received byte into tx_sr for autonomous echo/reply
                tx_sr   <= rx_sr;
                bit_cnt <= arg[3:0];
              end else if (arg[3]) begin
                // SET_LOOP: load outer byte-loop counter
                loop_cnt <= imm[3:0];
              end else begin
                // LOAD_TX: load immediate byte and reset CRC-16
                tx_sr     <= imm;
                bit_cnt   <= (arg[2:0] == 3'd0) ? 4'd8 : {1'b0, arg[2:0]};
                crc16_reg <= 16'hFFFF;
              end
              pc <= pc + 8'd1;
            end

            3'b100: begin // SHIFT_OUT (arg[4]: 0=LSB, 1=MSB; arg[3]: 0=push-pull uo_out[0], 1=open-drain uio_oe[0])
              if (arg[3]) begin
                io_oe_reg[0] <= ~tx_bit; // Open-drain SDA: drive low when tx_bit==0, release when 1
              end else begin
                tx_pins[0] <= tx_bit;
              end
              crc16_reg <= crc16_next_tx;
              if (arg[4]) begin
                tx_sr <= {tx_sr[6:0], 1'b0};
              end else begin
                tx_sr <= {1'b0, tx_sr[7:1]};
              end
              if (bit_cnt != 4'd0) begin
                bit_cnt <= bit_cnt - 4'd1;
              end
              pc <= pc + 8'd1;
            end

            3'b101: begin // SHIFT_IN (arg[4]: 0=LSB, 1=MSB; arg[1:0]=rx_mux pin; updates CRC-16 & pulses irq_reg)
              if (arg[4]) begin
                rx_sr <= {rx_sr[6:0], sel_pin};
              end else begin
                rx_sr <= {sel_pin, rx_sr[7:1]};
              end
              crc16_reg <= crc16_next_rx;
              if (bit_cnt == 4'd1) begin
                irq_reg <= 1'b1; // Byte-ready strobe
              end else begin
                irq_reg <= 1'b0;
              end
              if (bit_cnt != 4'd0) begin
                bit_cnt <= bit_cnt - 4'd1;
              end
              pc <= pc + 8'd1;
            end

            3'b110: begin // WAIT_PIN (arg[4]=0) or CMP_RX (arg[4]=1: flag err_reg if rx_sr != imm)
              if (arg[4]) begin
                if (rx_sr != imm) begin
                  err_reg <= 1'b1;
                end
                pc <= pc + 8'd1;
              end else begin
                if (sel_pin == arg[2]) begin
                  pc <= pc + 8'd1;
                end
              end
            end

            3'b111: begin // JMP (arg[1:0]: 00=always, 01=while bit_cnt!=0, 10=while loop_cnt!=0)
              case (arg[1:0])
                2'b00: pc <= imm;
                2'b01: begin
                  if (bit_cnt != 4'd0) begin
                    pc <= imm;
                  end else begin
                    pc <= pc + 8'd1;
                  end
                end
                2'b10: begin
                  if (loop_cnt != 4'd0) begin
                    loop_cnt <= loop_cnt - 4'd1;
                    pc       <= imm;
                  end else begin
                    pc <= pc + 8'd1;
                  end
                end
                default: pc <= imm;
              endcase
            end

            default: begin
              err_reg <= 1'b1;
              pc      <= 8'd0;
            end
          endcase
        end
      end
    end
  end

  assign uo_out[0]   = tx_pins[0];
  assign uo_out[1]   = diff_mode ? ~tx_pins[0] : tx_pins[1];
  assign uo_out[3:2] = tx_pins[3:2];
  assign uo_out[4]   = run_en && cs_sync[1]; // status_busy
  assign uo_out[5]   = err_reg;              // status_err (sticky mismatch/fault flag)
  assign uo_out[6]   = irq_reg;              // rx_valid / irq_out
  assign uo_out[7]   = pc[0];                // dbg_tick

  assign uio_out = io_out_reg;
  assign uio_oe  = io_oe_reg;

  wire _unused = &{ena, proto_rx[3], uio_sync2[7:1], 1'b0};

endmodule
