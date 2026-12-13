; Open-Drain I2C Master Frame (SCL = uio[1], SDA = uio[0])
; Convention: uio_out=0; uio_oe[0]=1 pulls SDA low, uio_oe[1]=1 pulls SCL low

    SET_OUT   0x00        ; Open-drain low drivers
    SET_OE    0x00        ; Bus idle: release SDA & SCL (pulled high externally)
    DELAY     2
    SET_OE    0x01        ; START condition: pull SDA low while SCL=1
    DELAY     2
    SET_OE    0x03        ; Pull SCL low (SCL=0, SDA=0)
    LOAD_TX   0xA6        ; Load 7-bit target address 0x53 + Write (0) = 0xA6
i2c_bit:
    SHIFT_OUT MSB, OD     ; Drive SDA open-drain via uio_oe[0]
    DELAY     1           ; SDA setup before SCL rises
    SET_OE    0x12, 0x00  ; Release SCL (SCL=1), preserve SDA
    DELAY     2           ; SCL high window
    SET_OE    0x12, 0x02  ; Pull SCL low (SCL=0), preserve SDA
    JMP_BIT   i2c_bit     ; Repeat 8 bits
    SET_OE    0x02        ; 9th clock: release SDA for target ACK
    SET_OE    0x00        ; Raise SCL=1 to sample ACK
    DELAY     2
    SET_OE    0x03        ; Pull SCL=0, SDA=0
    SET_OE    0x01        ; Raise SCL=1 while SDA=0
    DELAY     2
    SET_OE    0x00        ; STOP condition: release SDA (0->1) while SCL=1
halt:
    JMP       halt
