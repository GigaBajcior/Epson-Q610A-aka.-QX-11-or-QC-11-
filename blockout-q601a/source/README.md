# BlockOut for the Epson Q601A: source code and how it works

BlockOut needs an IBM graphics card (EGA, CGA, Tandy or Hercules), and the Q601A has none of them.
There is no source code for the game, so the port is a resident program, `QXHERC.COM`, which
pretends to be a Hercules card and patches the game in memory. The game files on the disk are not
changed.

## Building

```
python build.py
```

This takes the game files from `../BLOCKOUT_Q601A.img` and makes a new disk in `build/`. It needs
Python 3 and [NASM](https://www.nasm.us/) (`nasm` and `ndisasm` on the PATH).

| File | What it is |
|---|---|
| `qxherc.asm` | The Hercules emulation: graphics, text, sound, loading bar |
| `genpatch.py` | Finds the places to patch in `BL.EXE` and `BL2.OVL` and writes `patches.inc` |
| `patches.inc` | The patch tables (generated, kept here so that QXHERC can be built without the game) |
| `extboot.asm` | `EXTBOOT.COM`, turns on starting from an external drive |
| `mkscores.py` | Makes the sample high scores; also describes the score file format |
| `build.py` | Does all of the above and makes the disk image |

To build only QXHERC: `nasm -f bin -o QXHERC.COM qxherc.asm`

The patches fit `BL.EXE` of 70150 bytes and `BL2.OVL` of 76094 bytes. Each patch stores the original
bytes. QXHERC checks all of them first, and if any is different it does not patch that file at all.

## Running

`QXHERC`, then `BL H` (`H` selects Hercules without asking). `QXHERC /S` turns the sound off.
QXHERC takes about 105 KB of memory: 64 KB stands in for the Hercules memory and 32 KB is a copy of
what is on the screen.

## Patching

Both programs were written in Turbo C. QXHERC hooks INT 21h and recognises them by their start-up
code when they ask for the DOS version (AH=30h). Then it changes:

- segments B000h and B800h → the buffer in normal memory (46 places in `BL.EXE`, 36 in `BL2.OVL`)
- Hercules ports (3B4h, 3B8h, 3BAh, 3BFh) and the CGA test (3D4h, 3D5h) → NOP
- waiting for retrace → RET

and replaces some instructions with interrupts:

| Interrupt | Replaces | Does |
|---|---|---|
| F1h | setting the card mode | Clears the buffer, sets BIOS mode 7 |
| F2h | `out 3B8h` (page flip) | Remembers which page is visible |
| F3h–F6h | `out 42h`, `in 61h`, `out 61h`, `out 43h` | PC speaker on the SN76489 |
| F7h | `mov di,[40C1h]` at `BL2.OVL:37D3` | A block has landed: thump |
| F8h | free space at `BL.EXE:042E` | End of the silent logo |
| F9h | `cmp di,3` at `BL.EXE:114D` | Draws the "Ported for Q601A" line after the last credit box |

Offsets are in the program image, without the EXE header.

## Graphics

The Hercules picture is 720×348, the Q601A screen is 640×400. Nine pixels are squeezed into eight;
the dropped pixel is merged into its neighbour, so vertical lines do not disappear. The picture is
centred vertically.

Copying the whole screen is too slow for the CPU (about the speed of a 4.77 MHz 8088), so only differences are copied:

1. One line out of every four is compared with the copy of the screen. The outline of a block
   crosses every line between its top and bottom, so a moving block is always found.
2. Groups with a change, and their neighbours, are checked completely.
3. Only the changed bytes are converted and written.

Text screens (80×25) are compared with a copy too, and changed characters are drawn by the BIOS.

Drawing is done from the timer interrupt (INT 71h), with two rules that turned out to be essential:

- **No drawing during disk operations and for about 1 second after them.** External drives use the
  serial port at 38400 bps, and a busy interrupt loses characters.
- **After each drawing, the game gets a reserved share of time.** Otherwise the next drawing starts
  at once, and the game stands still.

## Sound

The PC speaker instructions are translated to the SN76489 (port 14h). Channel 0 plays tones. The game
also makes crackles by switching the speaker on and off quickly; channel 1, set to an inaudible
125 kHz, imitates that. The thump of a landing block (channel 2 and noise, 60 ms) is not in the
original game.

## Intro

In this copy of `BL.EXE` three calls at 042Bh–0433h had been replaced with NOPs. Two are restored in
memory: the California Dreams logo (0E9Ah) and the title screen with the authors (0F20h). The middle
one is not, because it is not known what was there.

## Two traps worth knowing

- **Keyboard input in DOS goes through INT 10h.** Epson's DOS reads the keyboard with INT 10h
  AH=4Bh (wait) and AH=4Ch (status in the zero flag). A program that hooks INT 10h must pass the
  flags back. QXHERC once did not, and the game waited forever for a key that was never pressed.
- **Text printed by the BIOS during the intro came out garbled** on the real machine, although not in
  the emulator. QXHERC therefore draws "Loading game..." straight to video memory, using the font
  in the ROM.

More about the hardware: [notes on the Q601A ROM](../../Docs/Q601A_ROM_notes.md).
