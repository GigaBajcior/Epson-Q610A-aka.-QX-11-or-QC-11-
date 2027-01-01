; EXTBOOT.COM - makes the Q601A start from the external drive (C:)
;   EXTBOOT        turn on        EXTBOOT /OFF   turn off (factory setting)
; Sets bit 5 of settings byte 0 in the CMOS (clock register 0Eh) through BIOS INT 18h:
;   AH=0 read, AH=1 write, BL = byte number, AL = value.
; Without this bit neither the BIOS (F107:045A) nor SYSINIT looks at the external drives.
        cpu 8086
        org 100h
        cld
        mov bp,2000h            ; mask: bit 5 on
        mov si,81h
.a:     lodsb
        cmp al,13
        je .go
        and al,0DFh
        cmp al,'F'              ; /OFF
        jne .a
        xor bp,bp
.go:    call rd
        and al,0DFh
        mov dx,bp
        or al,dh
        mov ah,1
        xor bx,bx
        push ax
        int 18h
        call rd
        pop dx
        cmp al,dl
        mov dx,msg_err
        jne .p
        mov dx,msg_on
        test al,20h
        jnz .p
        mov dx,msg_off
.p:     mov ah,9
        int 21h
        mov ax,4C00h
        int 21h
rd:     xor ax,ax
        xor bx,bx
        int 18h
        ret
msg_on  db 'Booting from external drive C: is ON. Reset the computer.',13,10,'Use EXTBOOT /OFF to restore the default.',13,10,'$'
msg_off db 'Booting from external drive C: is OFF.',13,10,'$'
msg_err db 'Error: the setting was not saved.',13,10,'$'
