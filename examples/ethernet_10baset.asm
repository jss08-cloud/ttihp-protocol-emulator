; 10BASE-T Ethernet (10 Mbps Manchester Encoding) @ 60 MHz (6 cycles / bit)
; Pin map: uo_out[0] = TX+, uo_out[1] = TX- (differential pair)
; Manchester convention: '1' = High-to-Low mid-bit, '0' = Low-to-High mid-bit

    SET_OUT   0x00        ; Idle (0V differential)
    DELAY     11

    ; --- Ethernet Preamble: Alternating 1-0 pattern (10101010 = 0x55) ---
    SET_LOOP  16          ; 16 Manchester bits of preamble
eth_preamble:
    SET_OUT   0x01        ; First half-bit: TX+=1, TX-=0 (3 cycles)
    DELAY     2
    SET_OUT   0x02        ; Second half-bit: TX+=0, TX-=1 (2 cycles + 1 loop cycle = 3)
    DELAY     1
    JMP_LOOP  eth_preamble

    ; --- Start Frame Delimiter (SFD) trailing '11' (two consecutive 1s) ---
    SET_OUT   0x01        ; Bit 6: '1' first half (3 cycles)
    DELAY     2
    SET_OUT   0x02        ; Bit 6: '1' second half (3 cycles)
    DELAY     2
    SET_OUT   0x01        ; Bit 7: '1' first half (3 cycles)
    DELAY     2
    SET_OUT   0x02        ; Bit 7: '1' second half (3 cycles)
    DELAY     2

    ; --- TP_IDL (Link Idle hold high for 250 ns = 15 cycles) ---
    SET_OUT   0x01
    DELAY     14
    SET_OUT   0x00        ; Return to quiescent idle
halt:
    JMP       halt
