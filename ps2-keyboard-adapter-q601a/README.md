# PS/2 keyboard adapter for the Epson Q601A (QX-11)

Use an ordinary PS/2 keyboard with the Epson Q601A (also known as the QX-11, QC-11 and Abacus). It is
made of an Arduino Pro Micro, two transistors and a few resistors, and plugs in instead of the
original keyboard.

With the Pro Micro you can also type from a PC: text typed or pasted in a terminal window goes to the
Q601A as key presses.

**State:** the circuit has been tested on a breadboard with a real Q601A. The printed circuit board
is designed but has not been made yet.

## Circuit

![Schematic](images/schematic.png)

| Part | Value |
|---|---|
| Board | Arduino Pro Micro, 5 V / 16 MHz (ATmega32U4) |
| Q1, Q2 | BC547 |
| R1 | 4.7 kΩ |
| R2, R3, R5 | 10 kΩ |
| R4 | 3.3 kΩ |
| D1 | 1N5817 (Schottky) |
| Connectors | PS/2 socket (mini-DIN 6) and a 5-pin plug for the Q601A |

Another NPN transistor will do, but **check its pins**: the 2N3904, for example, has collector and
emitter the other way round than the BC547.

D1 lets you connect USB and the Q601A at the same time. Without it, never do that: disconnect the red
wire first.

### Q601A keyboard connector

| Pin | Wire in the original cable | Signal | On the board |
|---|---|---|---|
| 1 | red | +5 V | +5V |
| 2 | yellow | ground | GND |
| 3 | pink | data, keyboard → computer | OUT |
| 4 | grey | 1200 Hz clock, not used | CLK |
| 5 | white | data, computer → keyboard | IN |

Both data lines are inverted (0 V when idle), and that is why the transistors are needed. The signals
are 1200 bps, 8 data bits, even parity, 1 stop bit. More in the
[notes on the ROM and hardware](../Docs/Q601A_ROM_notes.md#keyboard).

## Printed circuit board

![Board](images/board.png)

`pcb/q601a_ps2_adapter-gerber.zip` is ready to send to a board manufacturer: 58.4 × 39.4 mm, two
layers, all parts on the top side. The Pro Micro goes in with its parts facing up and the USB
connector towards the **USB side** label.

`pcb/q601a_ps2_adapter.fmk` is the project for [Foremka CAD](https://foremkacad.pl). Its labels are
partly in Polish, and the text on the board is older than in the gerber files. The copper is the same.

## Program

1. Open `q601a_ps2_kbd/q601a_ps2_kbd.ino` in the Arduino IDE.
2. Choose the board **Arduino Leonardo** (it works for the Pro Micro) and the right port.
3. Upload.

The program needs no extra libraries.

It also compiles for the Arduino Nano and Uno. Then PS/2 CLK goes to pin 2, and there is no typing
from a PC. Disconnect the Q601A while uploading, because the serial port is shared with USB.

## Keys

Keys are where you expect them, including `[ ] { } < >`, which are in other places on the original
keyboard. Some keys need explaining:

| PS/2 keyboard | Q601A |
|---|---|
| Pause, left Win | STOP (alone: pause; with Shift or Ctrl: BREAK) |
| Ctrl+C, Ctrl+Pause | BREAK, also stops a GW-BASIC program |
| Print Screen | Ctrl+DEL |
| Scroll Lock | Ctrl+BS |
| F11, F12 | Shift+F1, Shift+F2 |
| Right Alt | GRPH |
| Right Win, Menu | the two special keys |
| Num Lock | switches the numeric keypad between digits and arrows |

The Caps Lock lamp follows the Q601A.

## Typing from a PC

Connect the Pro Micro to the PC with USB and open its COM port in a terminal such as PuTTY, at any
speed except 1200. Everything you type or paste is typed on the Q601A.

Press **Ctrl+]** to open a command line:

| Command | What it does |
|---|---|
| `?` | Show the settings and help |
| `d 25` | Pause between characters, in ms (saved) |
| `e 300` | Pause after Enter, in ms (saved) |
| `m` | Show PS/2 codes and bytes to and from the Q601A |
| `t 32` | Send a raw Q601A key code (hexadecimal, **not ASCII**): 32 = space, 4E = Enter |

To send a whole file, for example a GW-BASIC listing, use the script (it needs `pip install pyserial`):

```
python q601a_type.py -p COM5 -f program.bas
python q601a_type.py -p COM5 "dir a:"
```

## If it does not work

- **The Q601A stops during start-up.** It waits for an answer from the keyboard without a time limit.
  Check the power, and the OUT and IN wires.
- **Keys do nothing or give wrong characters.** Type `m` in the command line (Ctrl+]) and press a key.
  You should see the PS/2 code and the byte sent to the Q601A.

## Credits

GigaBajcior and Claude Opus 5.6, 2027
