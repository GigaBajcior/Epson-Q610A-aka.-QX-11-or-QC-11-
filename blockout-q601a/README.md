# BlockOut for the Epson Q601A (QX-11)

The classic 3D falling-block game from 1989, now running on the Epson Q601A
(also known as the QX-11, QC-11 and Abacus).

![Title screen on a real Epson Q601A](images/title.jpg)

BlockOut was made for IBM PC compatibles and did not work on the Q601A. This version does:
graphics, sound, the original intro, demo mode and the Hall of Fame are all there.

## What you need

- An Epson Q601A (QX-11, QC-11 or Abacus) with the monochrome monitor
- 512 KB of memory (this is what it was tested with)
- A 360 KB floppy disk, or a floppy drive emulator

## How to start

1. Write `BLOCKOUT_Q601A.img` to a 360 KB floppy disk, or load it into your drive emulator.
2. Put the disk in drive A: and switch the computer on.
3. The game starts by itself. Press the space bar to skip the intro.

Loading takes about 15 seconds after the title screen. The bar at the bottom shows the progress.

Keep the disk write-enabled, so the game can save your high scores.

**Starting from DOS:** go to the drive with the game disk and type `BLOCKOUT`.

**Using an external drive (C:)?** The Q601A does not start from external drives by default.
Type `C:`, then `EXTBOOT`, and reset the computer. You only need to do this once, unless the
computer's battery is flat. `EXTBOOT /OFF` turns it off again.

## Controls

| Key | Action |
|---|---|
| Arrow keys | Move the block |
| Q, W, E | Rotate the block counter-clockwise |
| A, S, D | Rotate the block clockwise |
| Space | Drop the block |
| P | Pause |
| O | Sound on/off |
| Esc | End the game |

## Choosing a game

Press Enter on **Start Game** for a standard game, or open **Choose Setup** for something different:

- **Flat Fun** – flat blocks only, good for beginners
- **3-D Mania** – a small, narrow pit
- **Out of Control** – the full set of complex blocks

New to the game? Try **Practice Mode**, or leave the menu alone for a moment and watch the demo.

![Main menu](images/menu.jpg)

![Demo mode](images/game.jpg)

## Hall of Fame

The disk comes with a few made-up high scores, so you have someone to beat.

## Feedback

Tested on one real Q601A so far. If you try it on yours, please open an issue and say whether it
works, which drive you used and, if something goes wrong, what is on the screen. A photo helps a lot.

## Source code

The source code of this version and a description of how it works are in [source](source/).

## Credits

**BlockOut** (1989), published by California Dreams, © LDW, Inc.
Developed by P.Z. Karen Co. Development Group:

- Design and programming: Alexander Ustaszewski
- Programming: Mirek Zabłocki
- Graphics: Maciej Markuszewski
- Sounds: Dorota Błaszczak

**Q601A version** (2027): GigaBajcior and Claude Opus 5.6

This is an unofficial fan project for owners of a very rare computer.
