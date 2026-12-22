; 1-Wire standard-speed write-slot demonstration @ 33.33 MHz
; uio[0] is the shared open-drain data line:
;   uio_oe[0]=1 -> pull line LOW
;   uio_oe[0]=0 -> release line (external pull-up makes it HIGH)
;
; Standard-speed target: write-0 low >= 60 us; write-1 low 1..15 us;
; each slot >= 60 us. These are firmware timing targets, not yet measured
; silicon claims. At 33.33 MHz one cycle is approximately 30 ns.
;
; The SET_LOOP / JMP_LOOP sequence expands a long hold using short DELAYs.
; DELAY 255 holds for 256 cycles; each loop iteration also consumes branch
; overhead. Measure the final pad waveform on hardware before relying on it.

    SET_OUT   0x00        ; Auxiliary outputs cleared
    SET_OE    0x00        ; Release bus; external pull-up idles HIGH
    DELAY     66          ; Idle/recovery interval (~2 us)

    ; ---------------- WRITE-0 SLOT ----------------
    SET_OE    0x01        ; Pull 1-Wire bus LOW
    SET_LOOP  11          ; 12 delay blocks due to JMP_LOOP's final fall-through
ow0_hold:
    DELAY     255         ; 256-cycle low hold
    JMP_LOOP  ow0_hold
    SET_OE    0x00        ; Release bus HIGH
    DELAY     255         ; Recovery/high interval

    ; ---------------- WRITE-1 SLOT ----------------
    SET_OE    0x01        ; Pull bus LOW
    DELAY     32          ; 33 cycles (~0.99 us) low pulse
    SET_OE    0x00        ; Release bus; pull-up returns line HIGH
    SET_LOOP  7           ; 8 delay blocks
ow1_recovery:
    DELAY     255
    JMP_LOOP  ow1_recovery

    ; Leave bus released and stop executing useful work.
halt:
    JMP       halt
