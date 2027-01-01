# Epson Q601A (QX-11): notes on the ROM and hardware

Worked out by disassembling the two ROMs in [`ROMS`](../ROMS/) and, where marked **measured**, on a
real machine. Everything else comes from reading the code. Addresses are `segment:offset`, in hex.

## Memory map

| Address | Contents |
|---|---|
| 00000–7FFFF | RAM (512 KB in the expanded machine) |
| 80000–9FFFF | Video memory, seen through a window (see Video) |
| A0000, C0000 | ROM cartridges |
| E0000–E7FFF, E8000–EFFFF | `Q601A_ROMI.BIN` (32 KB, mirrored): ROM disk J:, MS-DOS 2.11 and COMMAND.COM |
| F0000–F7FFF, F8000–FFFFF | `Q601A_ROMID.BIN` (32 KB, mirrored): BIOS and part of DOS. Reset: `FFFF:0 → JMP F107:00C8` |

`Q601A_ROMID.BIN` in detail:

| File offset | Segment | Contents |
|---|---|---|
| 0000–041F | F000 | DOS start-up code (SYSINIT), CONFIG.SYS |
| 0420–106F | F042 | DOS drivers: CON, AUX, PRN, COM1–3, LPT1, CLOCK$, disks |
| 1070–655F | F107 | BIOS: self-test, interrupts, keyboard, floppy disks, RS-232, CMOS |
| 6560–7FFF | F656 | Data and fonts (8×16 font at F656:0008, 16 bytes per character) |

To disassemble, for example, the BIOS part:

```
ndisasm -b16 -e 0x1070 -o 0 Q601A_ROMID.BIN
```

## I/O ports

| Port | Use |
|---|---|
| 00h / 01h | Timer compare value (used by INT 71h) |
| 03h | Interrupt acknowledge / system control (80h = reset) |
| 04h | Interrupt mask (16 bits, copy in 0:078B) |
| 06h / 07h / 08h | Built-in RS-232: data / status / command |
| 0Ch / 0Dh | Keyboard: data / status (bit 0 ready to send, bit 1 byte received, bit 2 error) |
| 0Eh / 0Fh | Drive status / drive select, motor, RTS and DTR of the RS-232 |
| 10h / 11h | HD146818 clock: address / data (CMOS settings from register 0Eh) |
| 12h / 13h | µPD765 floppy controller: status / data |
| 14h | SN76489 sound chip (write only) |
| 7Eh | Configuration switches (copy in 0:0783) |
| 81h | Hard disk controller |

RS-232 status: bit 0 received, bits 1–3 errors, bit 5 transmitter empty, bit 6 sent. Writing 08h to
the command register makes the next write to 07h set the mode.

## Timer

Hardware timer interrupt: **INT 71h, about 400 Hz**. Every 22nd interrupt the BIOS adds 1 to the usual
tick counter at 0:046C and calls INT 1Ch, so programs see the normal 18.2 Hz.

## Video

Monochrome mode 7 is 640×400. Some BIOS variables:

| Address | Meaning |
|---|---|
| 0:080C | Copy of the video register at `8000:D068` |
| 0:085A | Scroll position (in lines) |

With **bit 7 of `8000:D068`** set, the screen can be written directly:

- lines 0–199: segment 8000h, offset line × 256
- lines 200–399: segment 9000h, offset (line − 200) × 256
- 80 bytes per line, highest bit on the left

## Sound (SN76489, port 14h)

- Tone: byte `1cc0dddd` (channel, low 4 bits of the divider), then `00dddddd` (high 6 bits)
- Volume: `1cc1tttt` (0 = loudest, 15 = silence)
- Noise: `11100brr` (b = white noise, rr = rate)

The chip clock is **4 MHz (measured)**, so frequency = 125000 / divider.

BIOS, INT 15h (AL = channel 0–3):

| AH | Function |
|---|---|
| 20h | Tone on: DX = divider, CH = attenuation |
| 21h | Volume only: CH = attenuation |
| 22h | As 20h, for the time in BX, then silence (the program waits) |

## Settings in CMOS

INT 18h reads (AH=0) and writes (AH=1) a settings byte: BL = number, AL = value. Byte 0 is clock
register 0Eh. The BIOS keeps a copy from 0:0750.

| Byte | Meaning |
|---|---|
| 0 | bits 0–3 country, bit 5 look for a system on external drives, bit 6 second built-in drive |
| 22h–27h | Disk assignment: 12 half-bytes, letter A..L → BIOS disk number |

Default disk assignment `01 23 45 67 89 AB`:

| Letter | Disk |
|---|---|
| A, B | Built-in left and right |
| C, D, E, F | External 1–4 (serial port) |
| G, H | Hard disks |
| I | RAM disk |
| J | ROM disk |
| K, L | ROM cartridges |

## Starting up

The BIOS (F107:0440) first tries to read the boot sector of each disk: built-in drives, external
drive 1 (only if CMOS byte 0 bit 5 is set), cartridges, hard disks, ROM disk. The code in the boot
sector is called at 0:7C00 only if the sector:

- starts with a jump (E9h or EBh),
- has the text `EPSON` at offset 3,
- and has bit 5 of the byte at offset 8 clear.

Ordinary Epson disks have a space (20h) at offset 8, so their boot sector is not run. Whatever is
called is expected to return.

Then DOS starts from the ROM. It looks for `\CONFIG.SYS` on the same kind of list: A:, B:, external
drive 1 (again only with bit 5), cartridges, hard disks, J:. **The disk with CONFIG.SYS becomes the
current one, and AUTOEXEC.BAT is run from it.** If there is no CONFIG.SYS anywhere, A: is current.

So a self-starting disk needs no system files. In drive A:, `AUTOEXEC.BAT` is enough; in an external
drive it also needs a `CONFIG.SYS`, and bit 5 must be set (`EXTBOOT` on the BlockOut disk does that).

## DOS and the BIOS

DOS uses some Epson additions to INT 10h:

| AH | Function |
|---|---|
| 4Ah | Write the character in AL (used by INT 29h) |
| 4Bh | Wait for a key |
| 4Ch | Is a key waiting? Answer in the zero flag |

Programs that hook INT 10h must return the flags unchanged for 4Ch.

## External floppy drives (Epson EPSP over RS-232)

Code: F107:2B2E to F107:3058. INT 13h passes DL < 80h to INT 40h; DL = 2–5 are the external drives.

- Unit number 31h (drives 1, 2) or 32h (drives 3, 4), two drives in each unit
- Computer number 25h
- 38400 bps, 8N1; the user's port settings are restored after each operation

One exchange:

```
Q601A → EOT 31 DID 25 ENQ                     ← ACK
Q601A → SOH 00 DID 25 FNC SIZ CKS             ← ACK
Q601A → STX text[SIZ+1] ETX CKS               ← ACK
Q601A → EOT
       ← SOH 01 25 DID FNC SIZ CKS     → ACK
       ← STX data[SIZ+1] ETX CKS       → ACK
       ← EOT
```

CKS makes the sum of all bytes from SOH or STX up to CKS equal to 0 (mod 256). NAK means repeat.

The functions are **not the same as on the TF-20**:

| FNC | Text from the Q601A | Reply | Notes |
|---|---|---|---|
| 0Dh | 00 | status | Initialise the unit (once) |
| 6Bh | 00 | 2 bytes | Stored in 0:1D01, not used otherwise |
| 6Dh | 00 | 4 bytes | Bytes 2–3 = max. number of 128-byte blocks per operation (0 hangs the BIOS) |
| 76h | 01 | status | |
| 70h | drive, head, track, sector, count, 01, N, EOT, GPL, DTL | count, status | Read sectors into the buffer |
| 73h | block number | 128 bytes | Get a block from the buffer |
| 74h | block number + 128 bytes | status | Put a block into the buffer |
| 71h | as 70h | count, status | Write the buffer to the disk |
| 75h | drive, head, track, N, EOT, gap, fill, GPL, DTL, (C,H,R,N)×EOT | status | Format a track |

N, EOT, GPL and DTL come from the INT 1Eh table (F042:0B5D: 512 bytes per sector, 9 sectors).

Error codes and the BIOS result: F9h → 80h (not ready), F8h → 40h, F7h/FAh/FBh → 10h,
F6h → 04h (sector not found), FDh → 03h (write protected).

The BIOS sends C0h to the keyboard before an operation and C1h after it.

A working implementation: [floppy drive emulator](../floppy-emulator-q601a/).

## Keyboard

Interrupt INT 75h (F107:1D32). The keyboard sends one byte per key press and repeats keys by itself.
Shift, Ctrl and similar keys send a byte when pressed and another when released.

### Connector and signals (measured)

| Pin | Wire colour in the original cable | Signal |
|---|---|---|
| 1 | red | +5 V |
| 2 | yellow | ground |
| 3 | pink | data, keyboard → computer (open collector, 10 kΩ pull-up in the keyboard) |
| 4 | grey | 1200 Hz clock from the computer |
| 5 | white | data, computer → keyboard (3.3 kΩ pull-up in the keyboard) |

- 1200 bps, 8 data bits, even parity, 1 stop bit, in both directions
- **Both data lines are inverted**: 0 V when idle, the start bit is +5 V
- Key repeat starts after 500 ms, then every 50 ms

A working replacement: [PS/2 keyboard adapter](../ps2-keyboard-adapter-q601a/).

### Commands from the computer

| Byte | Meaning |
|---|---|
| E0h | Identify, sent during the self-test. **The BIOS waits for the reply without a time limit** |
| 80h | Initialise |
| C0h / C1h | Stop / resume sending (around serial disk operations) |
| 40h / 41h | CAPS lamp off / on |
| 42h / 43h | Numeric mode off / on |
| 46h / 47h | Second lamp (KANA) off / on |

The original keyboard answers E0h with `FF 81`; 81h selects the key table without a numeric keypad
(F107:4C3E). The answer `FF 00` selects the full table below.

### Key codes (table at F107:4BAE, country 0)

| Code | Key | Code | Key |
|---|---|---|---|
| 01 | F17 (= Shift+F7) | 47 | `g` |
| 03 | F1 | 48 | `h` |
| 04 | F2 | 49 | `j` |
| 05 | F3 | 4A | `k` |
| 06 | F4 | 4B | `l` |
| 07 | F5 | 4C | `;` / `:` |
| 08 | F7 | 4D | `'` / `"` |
| 09 | F6 | 4E | RETURN |
| 0A | F8 | 4F | `/` / `?` |
| 0B | F9 | 51 | `q` |
| 0C | F10 | 52 | `w` |
| 0E | F11 (= Shift+F1) | 53 | `e` |
| 0F | F12 (= Shift+F2) | 54 | `r` |
| 15 | KP ENTER | 55 | `t` |
| 16 | KP . | 56 | `y` |
| 17 | KP 0 | 57 | `u` |
| 19 | KP 6 | 58 | `i` |
| 1A | KP 5 | 59 | `o` |
| 1B | KP 4 | 5A | `p` |
| 1C | KP (code A6h) | 5B | `{` / `}` |
| 1E | F14 (= Shift+F4) | 5C | `<` / `[` |
| 1F | F13 (= Shift+F3) | 5D | `>` / `]` |
| 25 | KP 3 | 5E | INS |
| 26 | KP 2 | 5F | special key (code A0h/A2h) |
| 27 | KP 1 | 61 | `2` / `@` |
| 28 | KP + | 62 | `3` / `#` |
| 29 | KP 9 | 63 | `4` / `$` |
| 2A | KP 8 | 64 | `5` / `%` |
| 2B | KP 7 | 65 | `6` / `^` |
| 2C | KP - | 66 | `7` / `&` |
| 2D | KP * | 67 | `8` / `*` |
| 2E | KP / | 68 | `9` / `(` |
| 2F | F20 (= Shift+F10) | 69 | `0` / `)` |
| 32 | SPACE | 6A | `-` / `_` |
| 33 | `z` | 6B | `=` / `+` |
| 34 | `x` | 6C | `\` / `\|` |
| 35 | `c` | 6D | BS |
| 36 | `v` | 6E | DEL |
| 37 | `b` | 6F | special key (code A1h/A3h) |
| 38 | `n` | 71 | F16 (= Shift+F6) |
| 39 | `m` | 72 | F15 (= Shift+F5) |
| 3A | `,` | 73 | STOP/BREAK (Shift = Break, alone = Pause) |
| 3B | `.` | 74 | ESC |
| 3C | ↑ (Shift: PgUp) | 75 | `` ` `` / `~` |
| 3D | ← (Shift: Home) | 76 | `1` / `!` |
| 3E | → (Shift: End) | 77 | TAB |
| 3F | ↓ (Shift: PgDn) | 78 | F19 (= Shift+F9) |
| 41 | F18 (= Shift+F8) | 84 / 85 | right Shift (release / press) |
| 42 | CAPS | 86 / 87 | left Shift |
| 43 | `a` | 88 / 89 | Alt |
| 44 | `s` | 8A / 8B | Ctrl |
| 45 | `d` | 8C / 8D | Alt2 (GRPH) |
| 46 | `f` | 8E / 8F | Ctrl2 |

`,` and `.` stay the same with Shift; `<` and `>` have their own keys (5Ch and 5Dh, with Shift `[` and
`]`), and `{` `}` are on 5Bh. Another country setting replaces some characters (F107:5208).
