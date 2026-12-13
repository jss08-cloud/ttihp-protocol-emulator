; Autonomous UART 8N1 RX->TX Echo (10 clock cycles per bit)
; Monitors ui_in[4] for start bit, samples 8 bits LSB-first, and echoes on uo_out[0]

start:
    SET_OUT   0x0F        ; TX idle high (uo_out[3:0] = 1111)
    LOAD_TX   0x00        ; Initialize bit_cnt = 8
    WAIT_PIN  0, 0        ; Stall until RX (ui_in[4]) falls low (start bit)
    DELAY     12          ; Offset 1.5 bit periods to center of Bit 0
rx_loop:
    SHIFT_IN  LSB, 0      ; Sample RX bit LSB-first into rx_sr
    DELAY     7           ; Complete 10-cycle bit period
    JMP_BIT   rx_loop     ; Loop 8 data bits
    DELAY     9           ; Skip stop bit
    MOV_RX_TX 8           ; Copy rx_sr -> tx_sr and reload bit_cnt = 8
    SET_OUT   0x0E        ; Drive TX start bit (0) on uo_out[0]
    DELAY     8
tx_loop:
    SHIFT_OUT LSB         ; Shift echoed byte LSB-first onto uo_out[0]
    DELAY     7
    JMP_BIT   tx_loop     ; Loop 8 data bits
    SET_OUT   0x0F        ; Drive TX stop bit (1)
    DELAY     9
    JMP       start       ; Continuously echo incoming frames
