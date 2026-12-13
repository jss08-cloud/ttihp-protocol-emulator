; USB Low-Speed (1.5 Mbps) Differential Transmitter @ 60 MHz (40 cycles / bit)
; Pin map: uo_out[0] = D+, uo_out[1] = D-
; Line states: J (Idle) = 0b10 (D+=0, D-=1), K = 0b01 (D+=1, D-=0), SE0 = 0b00

    SET_OUT   0x02        ; Bus Idle (J-state: D+=0, D-=1)
    DELAY     79          ; 2 bit-times idle guard

    ; --- USB SYNC Field (K-J-K-J-K-J-K-K = 0x80 NRZI) ---
    SET_LOOP  3           ; 3 pairs of K-J transitions (6 bits)
usb_sync:
    SET_OUT   0x01        ; K-state (40 cycles)
    DELAY     38
    SET_OUT   0x02        ; J-state (40 cycles)
    DELAY     37
    JMP_LOOP  usb_sync

    SET_OUT   0x01        ; Final two K bits of SYNC (80 cycles)
    DELAY     79

    ; --- USB DATA0 PID (0xC3 -> NRZI differential transitions) ---
    SET_OUT   0x02        ; Bit 0 (1 -> no change -> K? Wait: 0 toggles, 1 holds)
    DELAY     39
    SET_OUT   0x01        ; Bit 1 (1 -> hold)
    DELAY     39
    SET_OUT   0x02        ; Bit 2 (0 -> toggle to J)
    DELAY     39
    SET_OUT   0x01        ; Bit 3 (0 -> toggle to K)
    DELAY     39
    SET_OUT   0x02        ; Bit 4 (0 -> toggle to J)
    DELAY     39
    SET_OUT   0x01        ; Bit 5 (0 -> toggle to K)
    DELAY     39
    SET_OUT   0x01        ; Bit 6 (1 -> hold K)
    DELAY     39
    SET_OUT   0x01        ; Bit 7 (1 -> hold K)
    DELAY     39

    ; --- End-of-Packet (EOP): SE0 for 2 bit times (80 cycles), then J ---
    SET_OUT   0x00        ; SE0 (D+=0, D-=0)
    DELAY     79          ; 80 cycles (1.33 us)
    SET_OUT   0x02        ; Return to J-state (40 cycles)
    DELAY     39
halt:
    JMP       halt
