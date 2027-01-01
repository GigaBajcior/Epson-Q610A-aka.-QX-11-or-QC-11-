# Floppy drive emulator for the Epson Q601A (QX-11)

Use a PC as up to four external floppy drives for the Epson Q601A (also known as the QX-11,
QC-11 and Abacus). No extra hardware is needed, only a serial cable.

The Q601A sees disk images on the PC as drives **C:, D:, E: and F:**. You can read, write, format
and start programs from them, just like from real disks. This helps if your drives are broken, or if
you want to copy disk images to real floppies.

## What you need

- A PC with [Python 3.7 or newer](https://www.python.org/downloads/). It was used on Windows and
  tested on Linux.
- A serial port in the PC, or a USB to RS-232 adapter
- A 9-pin to 9-pin **null-modem** cable and a 9-pin to 25-pin adapter

**Use a real RS-232 adapter.** Bare USB-serial modules with 3.3 V or 5 V pins (such as those for
Arduino) use different voltages and can be damaged.

### Cable

No soldering is needed. A ready-made 9-pin null-modem cable with a 9-pin to 25-pin adapter works:
the 25-pin end goes into the RS-232C connector on the Q601A, the other end into the PC.

The cable must be a null-modem (crossed) one. An ordinary straight or extension cable looks the same
but will not work.

If you prefer to make your own cable, this is the wiring:

| Q601A (DB-25) | PC (DB-9) |
|---|---|
| 2 | 2 |
| 3 | 3 |
| 7 (ground) | 5 (ground) |
| 4 and 5 joined together | 7 and 8 joined together |
| 20 | 6 and 1 |
| 6 and 8 | 4 |

The first three wires carry the data. The others are the usual null-modem connections.

## Installation

1. Install Python. On Windows, tick **Add Python to PATH** in the installer.
2. Open a command prompt and type:

   ```
   pip install pyserial
   ```

3. With a USB adapter on Windows, look for **Latency Timer** in Device Manager (Ports → your COM
   port → Properties → Port Settings → Advanced). If it is there, set it to **1 ms**. Without this
   the disks still work, but several times slower.

## How to start

Connect the cable, then type (change `COM3` to your own port):

```
python q601a_fdd.py COM3 -1 C:\disks\GAME.img -2 C:\disks\WORK.img
```

`-1`, `-2`, `-3` and `-4` are the images for drives C:, D:, E: and F:. On the Q601A type `DIR C:`.
You should see the list of files, and the PC shows each read and write:

```
17:38:32 Drive 1 (C:) <- C:\disks\GAME.img  [40 cyl x 2 heads x 9 sect x 512 B]
17:38:32 Emulator ready, waiting for the Q601A ...
17:38:33 READ  C: c=0 h=0 s=1 n=1 (512 B)
```

On Windows you can also edit `start.bat` and double-click it. It loads
[BlockOut](../blockout-q601a/) and [CamelForth](../camelforth-q601a/) from this repository.

**Everything the Q601A writes is saved in the image file at once.** Keep a copy of important images,
or add `--ro` to make all of them read-only.

## Changing disks

Type these commands in the emulator window while it is running:

| Command | What it does |
|---|---|
| `ls` | Show what is in each drive |
| `mount 2 "C:\my disks\GAME.img"` | Put an image in drive 2 (D:) |
| `umount 2` | Take it out |
| `wp 1 on` | Write-protect drive 1 (`off` to remove) |
| `new "C:\disks\EMPTY.img" 360 MYDISK` | Make a blank, formatted 360 KB disk |
| `convert OLD.imd NEW.img` | Convert an ImageDisk file |
| `help` | Show all commands |
| `quit` | Exit |

Put paths with spaces in quotes. ImageDisk files (`.imd`) can be used directly, but are read-only.

## Making a disk from your own files

```
python q601a_mkimg.py MYDISK.img PROGRAM.COM README.TXT --label MYDISK
```

You can give a folder instead of a list of files. Keep file names short, as in DOS: up to
8 characters, a dot and up to 3 characters.

## Copying an image to a real floppy

With the image in drive 1 and a formatted disk in A:, type on the Q601A:

```
COPY C:*.* A:
```

## Starting the computer from the emulator

The Q601A does not start from external drives by default. To turn this on, put the BlockOut or
CamelForth disk in drive 1, type `C:`, then `EXTBOOT`, and reset the computer. You only need to do
this once, unless the computer's battery is flat. `EXTBOOT /OFF` turns it off again.

The disk in drive 1 must be made for starting, with the files `CONFIG.SYS` and `AUTOEXEC.BAT` on it.

## If it does not work

- **Nothing appears on the PC.** Check the COM port number, and that the
  cable is a null-modem one. To see whether anything
  arrives at all, run `python q601a_fdd.py COM3 --monitor` and type `DIR C:` on the Q601A. You should
  see `04 31 31 25 05`.
- **"Invalid drive specification" on the Q601A.** The drive letters have been changed in SETUP. Look
  under *Disk Assignment* for the external disks.
- **"Header not acknowledged, retrying" keeps appearing.** Add `--soh-delay 0.003` to the command.
- **It is slow.** Check the Latency Timer (see Installation). About 3 KB per second is normal.

## Credits

GigaBajcior and Claude Opus 5.6, 2027
