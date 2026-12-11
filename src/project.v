/*
 * Copyright (c) 2026 Sivasarvesh J
 * SPDX-License-Identifier: Apache-2.0
 *
 * Reprogrammable Cycle-Accurate Protocol Emulator ASIC (IHP 130nm)
 */

`default_nettype none

module tt_um_jss08_protocol_emulator (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when powered
    input  wire       clk,      // system clock (e.g., 50 MHz)
    input  wire       rst_n     // active-low reset
);

  // Pin assignments
  wire       prog_sck  = ui_in[0];
  wire       prog_mosi = ui_in[1];
  wire       prog_cs_n = ui_in[2];
  wire       run_en    = ui_in[3];
  wire [3:0] proto_rx  = ui_in[7:4];

  // Instruction Memory: 32 x 16-bit words
  reg [15:0] imem [0:31];

  // SPI Program Loader synchronizers & shift register
  reg [2:0]  sck_sync;
  reg [2:0]  cs_sync;
  reg [1:0]  mosi_sync;
  reg [15:0] prog_sr;
  reg [3:0]  prog_bit_cnt;
  reg [4:0]  prog_wr_addr;

  wire sck_rise = (sck_sync[2:1] == 2'b01);
  wire cs_fall  = (cs_sync[2:1]  == 2'b10);
  wire cs_low   = !cs_sync[1];

  // Execution Engine state
  reg [4:0]  pc;
  reg [7:0]  delay_cnt;
  reg [7:0]  tx_sr;
  reg [7:0]  rx_sr;
  reg [3:0]  bit_cnt;
  reg [3:0]  tx_pins;
  reg [7:0]  io_out_reg;
  reg [7:0]  io_oe_reg;
  reg        irq_reg;
  reg        err_reg;

  // Decode current instruction
  wire [15:0] instr  = imem[pc];
  wire [2:0]  opcode = instr[15:13];
  wire [4:0]  arg    = instr[12:8];
  wire [7:0]  imm    = instr[7:0];

  wire [3:0]  rx_mux  = {uio_in[0], proto_rx[2:0]};
  wire        sel_pin = rx_mux[arg[1:0]];

  integer i;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sck_sync     <= 3'b000;
      cs_sync      <= 3'b111;
      mosi_sync    <= 2'b00;
      prog_sr      <= 16'h0000;
      prog_bit_cnt <= 4'd0;
      prog_wr_addr <= 5'd0;

      pc           <= 5'd0;
      delay_cnt    <= 8'd0;
      tx_sr        <= 8'h00;
      rx_sr        <= 8'h00;
      bit_cnt      <= 4'd0;
      tx_pins      <= 4'b1111; // Idle high for UART/SPI CS
      io_out_reg   <= 8'h00;
      io_oe_reg    <= 8'h00;
      irq_reg      <= 1'b0;
      err_reg      <= 1'b0;

      for (i = 0; i < 32; i = i + 1) begin
        imem[i] <= 16'h0000;
      end
    end else begin
      // Synchronize async SPI loader inputs
      sck_sync  <= {sck_sync[1:0], prog_sck};
      cs_sync   <= {cs_sync[1:0], prog_cs_n};
      mosi_sync <= {mosi_sync[0], prog_mosi};

      if (cs_fall) begin
        prog_bit_cnt <= 4'd0;
        prog_wr_addr <= 5'd0;
      end

      // Program Mode (prog_cs_n == 0)
      if (cs_low) begin
        pc        <= 5'd0;
        delay_cnt <= 8'd0;
        irq_reg   <= 1'b0;
        if (sck_rise) begin
          prog_sr <= {prog_sr[14:0], mosi_sync[1]};
          if (prog_bit_cnt == 4'd15) begin
            imem[prog_wr_addr] <= {prog_sr[14:0], mosi_sync[1]};
            prog_wr_addr       <= prog_wr_addr + 5'd1;
            prog_bit_cnt       <= 4'd0;
          end else begin
            prog_bit_cnt <= prog_bit_cnt + 4'd1;
          end
        end
      end else if (run_en) begin
        // Execution Mode (prog_cs_n == 1 && run_en == 1)
        if (delay_cnt != 8'd0) begin
          delay_cnt <= delay_cnt - 8'd1;
        end else begin
          case (opcode)
            3'b000: begin // NOP / DELAY (imm + 1 cycles)
              delay_cnt <= imm;
              pc        <= pc + 5'd1;
            end

            3'b001: begin // SET_OUT (arg[3:0] = pin mask for tx_pins; 0000 = update all)
              if (arg[3:0] == 4'b0000) begin
                tx_pins <= imm[3:0];
              end else begin
                tx_pins <= (tx_pins & ~arg[3:0]) | (imm[3:0] & arg[3:0]);
              end
              io_out_reg[3:0] <= imm[7:4];
              pc              <= pc + 5'd1;
            end

            3'b010: begin // SET_OE
              io_oe_reg <= imm;
              pc        <= pc + 5'd1;
            end

            3'b011: begin // LOAD_TX
              tx_sr   <= imm;
              bit_cnt <= arg[3:0];
              irq_reg <= arg[4];
              pc      <= pc + 5'd1;
            end

            3'b100: begin // SHIFT_OUT (arg[4]=0: LSB first UART, 1: MSB first SPI/I2C)
              if (arg[4]) begin
                tx_pins[0] <= tx_sr[7];
                tx_sr      <= {tx_sr[6:0], 1'b0};
              end else begin
                tx_pins[0] <= tx_sr[0];
                tx_sr      <= {1'b0, tx_sr[7:1]};
              end
              if (bit_cnt != 4'd0) bit_cnt <= bit_cnt - 4'd1;
              pc <= pc + 5'd1;
            end

            3'b101: begin // SHIFT_IN (arg[4]=0: LSB first, 1: MSB first)
              if (arg[4]) begin
                rx_sr <= {rx_sr[6:0], sel_pin};
              end else begin
                rx_sr <= {sel_pin, rx_sr[7:1]};
              end
              if (bit_cnt != 4'd0) bit_cnt <= bit_cnt - 4'd1;
              pc <= pc + 5'd1;
            end

            3'b110: begin // WAIT_PIN: stall until sel_pin == arg[2]
              if (sel_pin == arg[2]) begin
                pc <= pc + 5'd1;
              end
            end

            3'b111: begin // JMP (arg[0]=0: always, arg[0]=1: while bit_cnt != 0)
              if (!arg[0] || (bit_cnt != 4'd0)) begin
                pc <= imm[4:0];
              end else begin
                pc <= pc + 5'd1;
              end
            end

            default: begin
              err_reg <= 1'b1;
              pc      <= 5'd0;
            end
          endcase
        end
      end
    end
  end

  assign uo_out[3:0] = tx_pins;
  assign uo_out[4]   = run_en && cs_sync[1]; // status_busy
  assign uo_out[5]   = err_reg;              // status_err
  assign uo_out[6]   = irq_reg;              // irq_out
  assign uo_out[7]   = pc[0];                // dbg_tick

  assign uio_out = io_out_reg;
  assign uio_oe  = io_oe_reg;

  wire _unused = &{ena, proto_rx[3], uio_in[7:1], rx_sr, 1'b0};

endmodule
