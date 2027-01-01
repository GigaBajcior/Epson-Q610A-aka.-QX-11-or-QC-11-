; QXHERC.COM - Hercules card emulation for BlockOut on the Epson Q601A (QX-11)
; Resident program:
;  - provides 64 KB of RAM in place of the Hercules memory (pages B000 and B800)
;  - when BL.EXE / BL2.OVL start (Turbo C, first INT 21h AH=30h) it applies
;    patches in memory: addresses B000/B800 -> buffer, card ports -> NOP,
;    mode setting -> INT F1h, page flip -> INT F2h, speaker ports -> INT F3h-F6h
;  - graphics 720x348: the visible page is copied to the Q601A VRAM (640x400)
;  - text 80x25 (B000): changed characters are drawn by the BIOS (INT 10h AH=09)
; Usage:  QXHERC   and then   BL H
        cpu 8086
        org 100h
start:  jmp install

old21   dd 0
old10   dd 0
old71   dd 0
old13   dd 0
cool    db 0            ; ticks without drawing after a disk operation
busy13  db 0
bufseg  dw 0
shseg   dw 0            ; 32 KB: copy of the page that is on the screen now
gmode   db 0            ; 0 = text, 1 = graphics
active  db 0            ; 1 = the game has set a mode (F1h)
dpage   db 0            ; visible page (0/1)
busy10  db 0
inr     db 0            ; drawing from the interrupt is in progress
tickc   db 0
lasttk  dw 0
sv_ss   dw 0
sv_sp   dw 0
gap     db 0            ; ticks to leave for the game before the next drawing
full    db 0            ; 1 = first copy after a mode change: whole screen
startt  dw 0
pending db 0            ; page needs redrawing
npatch  dw 0

YOFF    equ 26          ; 348 lines centred in 400

; ------------------------------------------------------------------ INT 21h
        db 'QH'
new21:  cmp ah,4Bh              ; the game loads BL2.OVL: show text and progress bar
        jne .n0
        cmp byte [cs:active],0
        je .n0
        cmp byte [cs:gmode],0
        je .n0
        call ldshow
.n0:    cmp ah,4Ch
        jne .n1
        cmp byte [cs:active],0
        je .n1
        mov byte [cs:active],0
        push ax
        push cx
        mov ah,01h              ; cursor as after BIOS start
        mov cx,400Fh
        int 10h
        call sndoff
        pop cx
        pop ax
.n1:    cmp ah,30h
        je .chk
.chain: jmp far [cs:old21]
.chk:   push bp
        mov bp,sp
        cmp word [bp+2],000Ch           ; return address just after INT 21h in Turbo C's c0
        jne .out
        push ax
        push bx
        push cx
        push dx
        push si
        push di
        push ds
        push es
        mov es,[bp+4]                   ; program CS = start of the image
        cmp word [es:3],892Eh           ; mov [cs:..],dx
        jne .done
        cmp word [es:8],30B4h           ; mov ah,30h
        jne .done
        mov ax,dx
        sub ax,[bp+4]                   ; DGROUP - CS
        mov si,tab_exe
        mov byte [cs:mute],1            ; no sound during the logo, until INT F8h
        cmp ax,0E06h
        je .apply
        mov byte [cs:mute],0
        mov si,tab_ovl
        cmp ax,0F00h
        jne .done
.apply: mov bx,[bp+4]
        push cs
        pop ds
        call patch
        mov ah,01h              ; cursor invisible
        mov cx,2000h
        int 10h
        mov byte [active],1
        mov ax,0FFFFh           ; the screen still shows DOS text: draw everything
        call shinv
.done:  pop es
        pop ds
        pop di
        pop si
        pop dx
        pop cx
        pop bx
        pop ax
.out:   pop bp
        jmp .chain

; DS:SI = table, BX = image segment. First check the whole table, then write.
patch:  mov byte [pmode],0
        push si
        call pwalk
        pop si
        jc .bad
        mov byte [pmode],1
        call pwalk
        inc word [npatch]
.bad:   ret

pwalk:  cld
.next:  lodsb
        or al,al
        jz .end
        mov dl,al               ; type: 1 bytes, 2 buffer segment, 3 segment+800h
        lodsw
        add ax,bx
        mov es,ax
        lodsb
        xor ah,ah
        mov di,ax
        lodsb
        mov cl,al               ; number of original bytes
        xor ch,ch
        cmp byte [pmode],0
        jne .wr
.cmp:   lodsb                   ; checking pass
        cmp [es:di],al
        jne .mism
        inc di
        loop .cmp
        cmp dl,1
        jne .next
        lodsb
        mov cl,al
        add si,cx
        jmp .next
.wr:    add si,cx               ; writing pass
        cmp dl,1
        jne .seg
        lodsb
        mov cl,al
        rep movsb
        jmp .next
.seg:   mov ax,[bufseg]
        cmp dl,2
        je .s0
        add ax,0800h
.s0:    mov [es:di],ax
        jmp .next
.mism:  stc
        ret
.end:   clc
        ret
pmode   db 0

; ------------------------------------------------------------------ INT 13h
; during disk operations (EPSP serial drives at 38400 bps!) the CPU must not be
; kept busy in an interrupt - characters from the RS-232 would be lost
new13:  mov [cs:ldnum],al       ; number of sectors (for the progress bar)
        inc byte [cs:busy13]
        mov byte [cs:cool],18
        pushf
        call far [cs:old13]
        pushf                   ; result flags (CF = error)
        cmp byte [cs:loading],0
        je .nl
        call ldbar
.nl:    dec byte [cs:busy13]
        mov byte [cs:cool],18
        push bp
        mov bp,sp               ; [bp+2]=BIOS flags [bp+4]=IP [bp+6]=CS [bp+8]=caller's flags
        push ax
        mov ax,[bp+2]
        and ax,0FDFFh
        and word [bp+8],0200h   ; IF stays as it was for the caller
        or [bp+8],ax
        pop ax
        pop bp
        popf
        iret

; ------------------------------------------------------------------ loading progress
LDY     equ 395                 ; screen lines below the game picture (26+348=374)
LDTY    equ 379                 ; text above the bar
LDTX    equ 32
LDX     equ (80-LDMAX)/2         ; bar centred
LDMAX   equ 56
; Text on the graphics screen also goes straight to VRAM, in the 8x16 font from the Epson
; ROM (F656:0008). Drawn by the BIOS (1.7-1.8) it came out on the real machine as 8x8
; characters with doubled codes, in two places at once. The exact cause is not known.
ldshow: push si
        push di
        mov byte [cs:loading],1
        mov word [cs:ldsec],0
        mov si,ldmsg
        mov di,(LDTY-200)*256+LDTX
        call gputs
        pop di
        pop si
        ret
; CS:SI = zero-terminated text, DI = address in 9000h: (row-200)*256+column
gputs:  pushf
        push ax
        push bx
        push cx
        push dx
        push si
        push di
        push ds
        push es
        cld
.c:     cs lodsb
        or al,al
        jz .e
        push si
        mov cl,16
        mul cl
        add ax,8+1              ; line 0 of the font is empty
        mov si,ax
        xor ax,ax
        mov ds,ax
        cli                     ; interrupts are off for one character only
        mov dl,[080Ch]
        mov ax,8000h
        mov es,ax
        mov al,dl
        or al,80h
        mov [es:0D068h],al      ; VRAM window
        mov ax,9000h
        mov es,ax
        mov ax,0F656h
        mov ds,ax
        mov bx,di
        mov cx,14
.r:     movsb
        add di,255
        loop .r
        mov di,bx
        inc di
        mov ax,8000h
        mov es,ax
        mov [es:0D068h],dl
        sti
        pop si
        jmp .c
.e:     pop es
        pop ds
        pop di
        pop si
        pop dx
        pop cx
        pop bx
        pop ax
        popf
        ret

; ------------------------------------------------------------------ INT F9h
; replaces "cmp di,3" in the loop drawing the credit boxes (BL.EXE:114D); text after the last one
PTY     equ 338                 ; above the P.Z. Karen Co. box (rows 359-373)
newF9:  cmp di,3
        jne .r
        push si
        push di
        mov si,ptmsg
        mov di,(PTY-200)*256+PTX
        call gputs
        pop di
        pop si
        cmp di,3
.r:     push bp                 ; return the comparison result in the flags, IF unchanged
        mov bp,sp
        push ax
        pushf
        pop ax
        and ax,0FDFFh
        and word [bp+6],0200h
        or [bp+6],ax
        pop ax
        pop bp
        iret
; bar straight to VRAM (little stack: called from inside DOS, between disk operations)
ldbar:  pushf
        push ax
        push bx
        push cx
        push es
        xor ax,ax
        mov es,ax
        mov al,[cs:ldnum]
        add ax,[cs:ldsec]
        mov [cs:ldsec],ax
        mov cl,3                ; 3 sectors = 8 pixels
        div cl
        cmp al,LDMAX
        jbe .k
        mov al,LDMAX
.k:     or al,al
        jz .x
        mov cl,al
        xor ch,ch               ; bar length in bytes
        cli
        mov al,[es:080Ch]
        mov ah,al
        or al,80h
        mov bx,8000h
        mov es,bx
        mov [es:0D068h],al      ; VRAM window
        mov bx,9000h
        mov es,bx
        mov bx,(LDY-200)*256+LDX
.b:     mov byte [es:bx],0FFh
        mov byte [es:bx+256],0FFh
        mov byte [es:bx+512],0FFh
        mov byte [es:bx+768],0FFh
        inc bx
        loop .b
        mov bx,8000h
        mov es,bx
        mov [es:0D068h],ah
.x:     pop es
        pop cx
        pop bx
        pop ax
        popf
        ret
loading db 0
ldnum   db 0
ldsec   dw 0
ldmsg   db 'Loading game...',0
ptmsg   db 'Ported for Q601A by GigaBajcior and Opus 5.6'
PTLEN   equ $-ptmsg
        db 0
PTX     equ (80-PTLEN)/2

; ------------------------------------------------------------------ INT 10h
new10:  cmp ah,4Bh              ; 4Bh/4Ch: Epson's DOS reads the keyboard through these (waiting
        je .kbd                 ; and status in ZF) - they must not go through us
        cmp ah,4Ch
        jne .vid
.kbd:   jmp far [cs:old10]
.vid:   or ah,ah                 ; mode set through the BIOS = text mode
        jnz .go
        cmp byte [cs:active],0
        je .go
        push ax                 ; an IBM card clears the text memory here
        push cx
        push di
        push es
        pushf
        cld
        mov es,[cs:bufseg]
        xor di,di
        mov cx,2000
        mov ax,0720h
        rep stosw
        mov byte [cs:loading],0
        mov byte [cs:gmode],0
        call shinv              ; AX=0720h: the BIOS is about to clear the screen
        popf
        pop es
        pop di
        pop cx
        pop ax
.go:    inc byte [cs:busy10]
        pushf
        call far [cs:old10]
        pushf                   ; pass the result flags to the caller (the caller's IF stays)
        dec byte [cs:busy10]
        push bp
        mov bp,sp               ; [bp+2]=BIOS flags, [bp+8]=caller's flags
        push ax
        mov ax,[bp+2]
        and ax,0FDFFh
        and word [bp+8],0200h
        or [bp+8],ax
        pop ax
        pop bp
        popf
        iret

; ------------------------------------------------------------------ INT F1h
; set Hercules mode: AL = 02h graphics / 20h text, BX = fill value, CX = word count
newF1:  mov byte [cs:active],0
        sti
        push ax
        push bx
        push cx
        push dx
        push di
        push es
        push ax
        mov es,[cs:bufseg]
        xor di,di
        mov ax,bx
        cld
        rep stosw
        mov es,[cs:shseg]
        xor di,di
        xor ax,ax
        mov cx,4000h
        rep stosw
        mov ax,0007h            ; BIOS mode 7 of the Q601A: clears the screen, resets scrolling
        int 10h
        mov ah,01h              ; cursor invisible (if the BIOS supports it)
        mov cx,2000h
        int 10h
        call hidecur
        pop ax
        mov byte [cs:dpage],0
        test al,02h
        jz .txt
        mov byte [cs:gmode],1
        mov byte [cs:full],1
        mov byte [cs:pending],1
        jmp .x
.txt:   mov byte [cs:gmode],0
        mov ax,0720h            ; the BIOS has just cleared the screen
        call shinv
.x:     mov byte [cs:active],1
        pop es
        pop di
        pop dx
        pop cx
        pop bx
        pop ax
        iret

hidecur:mov ah,02h              ; cursor to the bottom right corner (outside the game picture)
        xor bh,bh
        mov dx,184Fh
        int 10h
        ret

shinv:  push ax
        push cx
        push di
        push es
        push cs
        pop es
        mov di,shadow
        mov cx,2000
        cld
        rep stosw
        pop es
        pop di
        pop cx
        pop ax
        ret

; ------------------------------------------------------------------ INT F2h
; flip the visible page: AL = 0Ah (page 0) / 8Ah (page 1)
newF2:  push ax
        rol al,1
        and al,1
        mov [cs:dpage],al
        mov byte [cs:pending],1
        pop ax
        iret

; ------------------------------------------------------------------ sound
; PC speaker -> SN76489 (port 14h, 4 MHz clock - measured). Game instructions replaced 1:1:
;   out 42h,al -> INT F3h   in al,61h -> INT F4h   out 61h,al -> INT F5h   out 43h,al -> INT F6h
; Channel 0 plays the tone. Channel 1 (divider 1 = 125 kHz, inaudible) acts as a constant level:
; the game switches the speaker on and off at 25 kHz to make crackles.
newF6:  mov byte [cs:pitff],0   ; counter mode: the next byte is the low one
        iret
newF3:  xor byte [cs:pitff],1
        jz .hi
        mov [cs:pitlo],al
        iret
.hi:    push ax
        push dx
        mov ah,al
        mov al,[cs:pitlo]
        mov dx,6866             ; SN divider = PIT divider * 125000/1193182
        mul dx
        add ax,8000h
        adc dx,0
        cmp dx,1023
        jbe .ok
        mov dx,1023
.ok:    mov [cs:snn],dx
        call sndupd
        pop dx
        pop ax
        iret
newF4:  mov al,[cs:p61]
        iret
newF5:  mov [cs:p61],al
        call sndupd
        iret

; sets the channels from p61 (bit 1 speaker, bit 0 counter) and snn; IF = 0
sndupd: push ax
        push cx
        push dx
        xor dx,dx               ; DX = 0: silence, FFFF: constant level, otherwise tone
        test byte [cs:p61],2
        jz .set
        dec dx
        test byte [cs:p61],1
        jz .set
        cmp word [cs:snn],8     ; above 15.6 kHz, inaudible anyway
        jb .set
        mov dx,[cs:snn]
.set:   cmp dx,[cs:sncur]
        je .x
        mov [cs:sncur],dx
        mov al,[cs:silent]
        or al,[cs:mute]
        jne .x
        mov ax,9FBFh            ; AH = channel 0 volume, AL = channel 1 volume
        or dx,dx
        jz .v
        js .dc
        mov al,dl
        and al,0Fh
        or al,80h
        out 14h,al
        mov cl,4
        shr dx,cl
        mov al,dl
        out 14h,al
        mov ax,92BFh
        jmp .v
.dc:    mov ax,9FB2h
.v:     out 14h,al
        mov al,ah
        out 14h,al
.x:     pop dx
        pop cx
        pop ax
        ret
; BL.EXE calls this right after the "California Dreams presents" logo (image 042E): end of silence
newF8:  mov byte [cs:mute],0
        mov word [cs:sncur],7FFFh       ; state unknown: the next sndupd writes everything
        call sndupd
        iret
; Thump when a block lands (not in the original). The game calls INT F7h in place of
; "mov di,[40C1h]" at the start of the function that puts a block into the pit (BL2.OVL:37D3).
KNLEN   equ 24                  ; length in timer interrupts of 2.5 ms
newF7:  mov di,[40C1h]
        cmp byte [2E58h],0      ; the game's sound switch (key O)
        je .x
        cmp byte [cs:silent],0
        jne .x
        mov word [cs:knn],400   ; about 310 Hz, falling to about 160
        mov byte [cs:knock],KNLEN
        push ax
        mov al,0E6h             ; white noise, lowest
        out 14h,al
        pop ax
.x:     iret
; one envelope step, from the 400 Hz interrupt, IF = 0
knstep: push ax
        push cx
        push dx
        dec byte [cs:knock]
        jz .off
        mov dx,[cs:knn]
        add word [cs:knn],16
        mov al,dl
        and al,0Fh
        or al,0C0h
        out 14h,al
        mov cl,4
        shr dx,cl
        mov al,dl
        out 14h,al
        mov ah,KNLEN
        sub ah,[cs:knock]       ; which step: 1..KNLEN-1
        mov al,ah
        shr al,1
        add al,0D3h             ; tone: -6 dB and getting quieter
        out 14h,al
        mov al,ah
        add al,6                ; the noise fades twice as fast
        cmp al,15
        jbe .n
        mov al,15
.n:     or al,0F0h
        out 14h,al
        jmp .x
.off:   mov al,0DFh
        out 14h,al
        mov al,0FFh
        out 14h,al
.x:     pop dx
        pop cx
        pop ax
        ret
knock   db 0
knn     dw 0

sndoff: push ax                 ; silence, and channel 1 at 125 kHz
        mov byte [cs:knock],0
        mov al,0DFh
        out 14h,al
        mov al,0FFh
        out 14h,al
        mov word [cs:sncur],0
        mov byte [cs:p61],0
        mov al,9Fh
        out 14h,al
        mov al,0BFh
        out 14h,al
        mov al,0A1h
        out 14h,al
        xor al,al
        out 14h,al
        pop ax
        ret
pitff   db 0
pitlo   db 0
p61     db 0
silent  db 0
mute    db 0                    ; 1 = the logo is on the screen
snn     dw 0
sncur   dw 0

; ------------------------------------------------------------------ INT 71h (Q601A timer)
new71:  pushf
        call far [cs:old71]     ; BIOS: counter, EOI, INT 1Ch (interrupt at ~400 Hz)
        cmp byte [cs:knock],0
        je .nk
        call knstep
.nk:
        cmp byte [cs:inr],0
        jne .ret
        cmp byte [cs:busy13],0  ; disk operation in progress
        jne .ret
        push ax
        push ds
        xor ax,ax
        mov ds,ax
        mov ax,[046Ch]          ; act only on a new 18.2 Hz tick
        cmp ax,[cs:lasttk]
        mov [cs:lasttk],ax
        pop ds
        pop ax
        je .ret
        cmp byte [cs:cool],0    ; the disk was used recently - wait
        je .c0
        dec byte [cs:cool]
        jmp .ret
.c0:    cmp byte [cs:gap],0     ; time reserved for the game
        je .go
        dec byte [cs:gap]
        jmp .ret
.go:    mov byte [cs:inr],1
        mov [cs:sv_ss],ss
        mov [cs:sv_sp],sp
        push cs
        pop ss
        mov sp,stktop
        sti
        push ax
        push bx
        push cx
        push dx
        push si
        push di
        push ds
        push es
        push bp
        mov ax,[cs:lasttk]
        mov [cs:startt],ax
        inc byte [cs:tickc]
        cmp byte [cs:active],0
        je .done
        cmp byte [cs:gmode],0
        je .text
        cmp byte [cs:tickc],9   ; graphics: refresh every ~0.5 s or after a page flip
        jae .cp
        cmp byte [cs:pending],0
        je .done
.cp:    mov byte [cs:tickc],0
        mov byte [cs:pending],0
        call gcopy
        jmp .meas
.text:  cmp byte [cs:busy10],0
        jne .done
        call tdraw
; Drawing took D ticks -> the game gets at least D/2+2 ticks. Without this, on the slow CPU
; the next drawing would start at once and the game would stand still.
.meas:  xor ax,ax
        mov ds,ax
        mov ax,[046Ch]
        mov [cs:lasttk],ax
        sub ax,[cs:startt]
        cmp ax,40
        jbe .m1
        mov ax,40               ; (midnight: the counter is reset)
.m1:    shr ax,1
        add al,2
        mov [cs:gap],al
.done:  pop bp
        pop es
        pop ds
        pop di
        pop si
        pop dx
        pop cx
        pop bx
        pop ax
        cli
        mov ss,[cs:sv_ss]
        mov sp,[cs:sv_sp]
        mov byte [cs:inr],0
.ret:   iret

; ------------------------------------------------------------------ text
; compares the B000 buffer (80x25 text) with the copy and draws changed characters via the BIOS
tdraw:  mov ds,[cs:bufseg]
        push cs
        pop es
        cld
        xor si,si
        mov bp,40               ; limit of BIOS calls at a time
.scan:  mov cx,4000
        sub cx,si
        jbe .end
        shr cx,1
        lea di,[si+shadow]
        repe cmpsw
        je .end
        dec si
        dec si
        mov ax,si               ; changed character: row and column
        shr ax,1
        mov cl,80
        div cl
        mov dh,al
        mov dl,ah
        mov bx,80
        sub bl,dl               ; characters left to the end of the row
        mov ax,[si]
        lea di,[si+shadow]
        xor cx,cx
.run:   cmp [si],ax             ; a run of equal characters = one call
        jne .rend
        stosw
        inc si
        inc si
        inc cx
        dec bx
        jnz .run
.rend:  push cx
        push ax
        mov ah,02h
        xor bh,bh
        int 10h
        pop ax
        pop cx
        mov bl,ah
        or al,al
        jnz .c
        mov al,' '
.c:     mov ah,09h
        xor bh,bh
        int 10h
        dec bp
        jnz .scan
.end:   cmp bp,40
        je .ret
        call hidecur
.ret:   ret

; ------------------------------------------------------------------ graphics
; copies the visible Hercules page (720x348, 4 banks of 8 KB, 90 B per line)
; to the Q601A VRAM: line r<200 -> 8000:r*256, r>=200 -> 9000:(r-200)*256
; Only differences from the copy of what is already on the screen (shseg).
; 1) Scouting: one line out of every four is compared. The outline of a block crosses
;    every line between its top and bottom, so a change shows up at once.
;    The scouted line changes with every copy, so the next one catches small details.
; 2) Groups of four with a change, and their neighbours, are checked completely.
; 3) Only bytes from the difference to the end of its 9 -> 8 group are converted.
gcopy:  push ax
        push bx
        push cx
        push dx
        push si
        push di
        push ds
        push es
        push bp
        cld
        xor ax,ax
        mov ds,ax
        mov al,[080Ch]          ; VRAM window register: as found, and with the window on
        mov [cs:winoff],al
        or al,80h
        mov [cs:winon],al
        mov ax,[085Ah]          ; BIOS scrolling
        add ax,YOFF
.w:     cmp ax,400
        jb .w1
        sub ax,400
        jmp .w
.w1:    mov [cs:row],ax
        mov ax,[cs:bufseg]
        cmp byte [cs:dpage],0
        je .p0
        add ax,0800h
.p0:    mov ds,ax               ; DS = source page
        mov es,[cs:shseg]       ; ES = copy of the screen
        cmp byte [cs:full],0
        je .nf
        mov byte [cs:full],0
        xor si,si               ; copy := NOT page, so every byte differs
        xor di,di
        mov cx,4000h
.inv:   lodsw
        not ax
        stosw
        loop .inv
.nf:    mov ax,[cs:phase]       ; scouted line: 0, 2000h, 4000h, 6000h
        add ax,2000h
        and ax,6000h
        mov [cs:phase],ax
        mov word [cs:prevch],0  ; prevch and skipd
        xor bx,bx
        mov dx,87
.q:     mov si,bx
        add si,[cs:phase]
        mov di,si
        mov cx,45
        repe cmpsw
        jne .chg
        cmp byte [cs:prevch],0
        jne .edge
        mov byte [cs:skipd],1
.nq:    add bx,90
        add word [cs:row],4
        dec dx
        jnz .q
        pop bp
        pop es
        pop ds
        pop di
        pop si
        pop dx
        pop cx
        pop bx
        pop ax
        ret
.edge:  call quad               ; lower edge of a change
        mov al,[cs:chg]
        mov [cs:prevch],al
        mov byte [cs:skipd],0
        jmp .nq
.chg:   cmp byte [cs:skipd],0
        je .c1
        sub bx,90               ; upper edge: the skipped group above
        sub word [cs:row],4
        call quad
        add bx,90
        add word [cs:row],4
.c1:    call quad
        mov word [cs:prevch],1  ; prevch=1, skipd=0
        jmp .nq

; four lines from BX (bank 0), screen row [row]; preserves BX, DX
quad:   mov byte [cs:chg],0
        push word [cs:row]
        push bx
%rep 3
        call line
        add bx,2000h
        inc word [cs:row]
%endrep
        call line
        pop bx
        pop word [cs:row]
        ret

line:   mov si,bx
        mov di,bx
        mov cx,45
        repe cmpsw
        jne .d
        ret
.d:     mov byte [cs:chg],1
        mov ax,[cs:row]
        mov cx,8000h
        cmp ax,400
        jb .r0
        sub ax,400
.r0:    cmp ax,200
        jb .r1
        sub ax,200
        mov ch,90h
.r1:    mov [cs:vseg],cx
        mov ah,al
        xor al,al
        mov [cs:voff],ax
        cli
        mov cx,8000h            ; turn the VRAM window on
        mov es,cx
        mov al,[cs:winon]
        mov [es:0D068h],al
        mov es,[cs:shseg]
.d1:    dec si                  ; difference in the word before SI: which byte?
        dec si
        mov al,[si]
        cmp al,[es:si]
        jne .d2
        inc si
.d2:    mov di,si
        sub di,bx               ; byte number in the line
        cmp di,90
        jae line.end
        xor ch,ch
        mov cl,[cs:di+trem]     ; bytes to the end of the group
        mov al,[cs:di+tvo]      ; first screen byte it affects
        xor ah,ah
        mov bp,ax
        mov di,si
        rep movsb               ; copy; SI = start of the next group
        mov di,[cs:voff]
        add di,bp
        mov es,[cs:vseg]
        and bp,7
        shl bp,1
        jmp [cs:bp+jtab]
; each screen byte = 8 pixels; the ninth (in CF) is merged into the eighth, so that
; vertical lines do not disappear
j0:     mov al,[si-8]
        add al,al
        mov al,[si-9]
        jnc j0s
        or al,1
j0s:    stosb
%assign j 1
%rep 7
j%[j]:  mov ax,[si-9+j]
        xchg al,ah
%if j < 4
  %rep j
        shl ax,1
  %endrep
        add al,al
        mov al,ah
%elif j == 7
        shr ax,1
%else
        mov cl,8-j
        shr ax,cl
%endif
        jnc j%[j]s
        or al,1
j%[j]s: stosb
%assign j j+1
%endrep
        mov es,[cs:shseg]
        mov cx,bx
        add cx,90
        sub cx,si
        jbe line.end
        inc cx
        shr cx,1
        mov di,si
        repe cmpsw
        je line.end
        jmp line.d1
line.end:
        mov cx,8000h            ; restore the window state
        mov es,cx
        mov al,[cs:winoff]
        mov [es:0D068h],al
        mov es,[cs:shseg]
        sti
        ret

row     dw 0
phase   dw 0
prevch  db 0                    ; (order: prevch, skipd)
skipd   db 0
chg     db 0
winon   db 0
winoff  db 0
vseg    dw 0
voff    dw 0
jtab    dw j0,j1,j2,j3,j4,j5,j6,j7
trem:
%assign i 0
%rep 90
        db 9-(i % 9)
%assign i i+1
%endrep
tvo:
%assign i 0
%rep 90
  %if (i % 9) == 0
        db (i/9)*8
  %else
        db (i/9)*8+(i % 9)-1
  %endif
%assign i i+1
%endrep

%include "patches.inc"

shadow: times 2000 dw 0FFFFh
        times 256 dw 0
stktop:
resend:

; ------------------------------------------------------------------ installation
install:
        mov dx,msg_hello
        mov ah,9
        int 21h
        mov si,81h              ; /S on the command line = no sound
.arg:   lodsb
        cmp al,13
        je .arge
        cmp al,'/'
        jne .arg
        lodsb
        and al,0DFh
        cmp al,'S'
        jne .arg
        mov byte [silent],1
        mov dx,msg_sil
        mov ah,9
        int 21h
.arge:
        mov ax,3521h            ; already installed?
        int 21h
        cmp word [es:bx-2],'QH'
        jne .new
        mov dx,msg_already
        mov ah,9
        int 21h
        mov ax,4C01h
        int 21h
.new:   mov ax,progend+15
        mov cl,4
        shr ax,cl               ; paragraphs of the resident part (from CS:0)
        mov bx,cs
        add bx,ax
        mov [bufseg],bx
        add bx,1000h
        mov [shseg],bx
        add ax,1800h            ; + 64 KB buffer + 32 KB screen copy
        mov [keep],ax
        mov bx,cs
        add bx,ax
        cmp bx,[2]              ; end of memory from the PSP
        jbe .memok
        mov dx,msg_nomem
        mov ah,9
        int 21h
        mov ax,4C01h
        int 21h
.memok: mov es,[bufseg]         ; clear the buffer
        xor di,di
        mov cx,8000h
        xor ax,ax
        cld
        rep stosw
        mov es,[shseg]
        xor di,di
        mov cx,4000h
        rep stosw
        mov ax,3521h
        int 21h
        mov [old21],bx
        mov [old21+2],es
        mov ax,3510h
        int 21h
        mov [old10],bx
        mov [old10+2],es
        mov ax,3513h
        int 21h
        mov [old13],bx
        mov [old13+2],es
        mov ax,3571h
        int 21h
        mov [old71],bx
        mov [old71+2],es
        mov dx,new21
        mov ax,2521h
        int 21h
        mov dx,new10
        mov ax,2510h
        int 21h
        mov dx,newF1
        mov ax,25F1h
        int 21h
        mov dx,newF2
        mov ax,25F2h
        int 21h
        mov dx,newF3
        mov ax,25F3h
        int 21h
        mov dx,newF4
        mov ax,25F4h
        int 21h
        mov dx,newF5
        mov ax,25F5h
        int 21h
        mov dx,newF6
        mov ax,25F6h
        int 21h
        mov dx,newF7
        mov ax,25F7h
        int 21h
        mov dx,newF8
        mov ax,25F8h
        int 21h
        mov dx,newF9
        mov ax,25F9h
        int 21h
        call sndoff
        mov dx,new71
        mov ax,2571h
        int 21h
        mov dx,new13
        mov ax,2513h
        int 21h
        mov dx,msg_ok
        mov ah,9
        int 21h
        mov dx,[keep]
        mov ax,3100h
        int 21h

keep    dw 0
msg_hello   db 'QXHERC 2.4 - Hercules for BlockOut on Epson Q601A',13,10,'$'
msg_sil     db 'Sound is off (/S).',13,10,'$'
msg_ok      db 'Installed. Start the game with:  BL H',13,10,'$'
msg_already db 'QXHERC is already installed.',13,10,'$'
msg_nomem   db 'Not enough memory (about 110 KB needed).',13,10,'$'
progend:
