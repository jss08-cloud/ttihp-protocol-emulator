; Full-Duplex SPI Mode 0 Master (MSB-first)
; Transmits 0x5A on MOSI (uo_out[0]) while sampling MISO (ui_in[4]) and verifying 0x3C

    SET_OUT   0x0B        ; CS_N=1 (uo_out[1]), SCK=0 (uo_out[2]), MOSI=1
    SET_OUT   0x09        ; Assert CS_N=0
    LOAD_TX   0x5A        ; Load TX byte 0x5A, bit_cnt=8
spi_bit:
    SHIFT_OUT MSB         ; Drive MSB onto MOSI (uo_out[0])
    DELAY     1           ; Data setup margin before rising SCK
    SET_OUT   0x0E, 0x0C  ; SCK=1 (masked update preserves MOSI & CS_N)
    SHIFT_IN  MSB, 0      ; Sample MISO (ui_in[4]) on rising edge
    SET_OUT   0x0E, 0x08  ; SCK=0
    JMP_BIT   spi_bit     ; Repeat for all 8 bits
    SET_OUT   0x0B        ; Deassert CS_N=1
    CMP_RX    0x3C        ; Assert sticky error flag (uo_out[5]) if MISO != 0x3C
halt:
    JMP       halt
