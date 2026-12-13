; Custom Timing-Sensitive Pulse-Width Protocol (WS2812B-style T1H / T0H)
; Demonstrates post-fabrication protocol generality via cycle-exact DELAY

    SET_OUT   0x00        ; Line idle low
    ; Bit 1: 8 cycles high, 4 cycles low
    SET_OUT   0x01
    DELAY     6
    SET_OUT   0x00
    DELAY     2
    ; Bit 0: 3 cycles high, 9 cycles low
    SET_OUT   0x01
    DELAY     1
    SET_OUT   0x00
    DELAY     7
    ; Bit 1: 8 cycles high, 4 cycles low
    SET_OUT   0x01
    DELAY     6
    SET_OUT   0x00
    DELAY     2
halt:
    JMP       halt
