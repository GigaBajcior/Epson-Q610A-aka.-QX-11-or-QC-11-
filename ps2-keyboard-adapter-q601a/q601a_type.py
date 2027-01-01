#!/usr/bin/env python3
"""
q601a_type.py - types text on the Epson Q601A through the keyboard adapter (USB port of the Pro Micro).

The adapter turns every character it receives into a key press and keeps the right pace
(the pauses between characters and after Enter are set in the adapter: Ctrl+] d / e).

Examples:
    python q601a_type.py -p COM5                 -> types "dir" + Enter
    python q601a_type.py -p COM5 "dir a:"        -> any command + Enter
    python q601a_type.py -p COM5 -n "LIST"       -> without Enter at the end
    python q601a_type.py -p COM5 -f program.bas  -> sends a whole file (e.g. a GW-BASIC listing)

Requires: pip install pyserial
"""
import argparse
import sys
import time

import serial


def main():
    ap = argparse.ArgumentParser(description="Types text on the Epson Q601A through the PS/2 adapter")
    ap.add_argument("text", nargs="?", default="dir", help='text to type (default "dir")')
    ap.add_argument("-p", "--port", required=True, help="serial port of the adapter, e.g. COM5 or /dev/ttyACM0")
    ap.add_argument("-n", "--no-enter", action="store_true", help="do not add Enter at the end")
    ap.add_argument("-f", "--file", help="send a text file instead of the text")
    ap.add_argument("--char-ms", type=float, default=70, help="time per character in ms (default 70)")
    ap.add_argument("--enter-ms", type=float, default=500, help="time per Enter in ms (default 500)")
    args = ap.parse_args()

    if args.file:
        with open(args.file, "r", encoding="ascii", errors="replace") as f:
            data = f.read()
        # line ends -> CR (the adapter takes CR LF as one Enter, but this is cleaner)
        data = data.replace("\r\n", "\r").replace("\n", "\r")
    else:
        data = args.text + ("" if args.no_enter else "\r")

    payload = data.encode("ascii", errors="replace")
    # Send one line at a time and wait until the adapter has typed it. If everything were
    # sent at once, the rest would wait in the driver buffer and be lost when the port closes.
    # Note: do NOT use 1200 bps - opening the port of a Pro Micro at that speed resets the board.
    lines = payload.split(b"\r")
    with serial.Serial(args.port, 115200, timeout=1, write_timeout=60) as s:
        s.dtr = True
        time.sleep(0.1)
        for i, line in enumerate(lines):
            last = (i == len(lines) - 1)
            chunk = line if last else line + b"\r"
            if not chunk:
                continue
            s.write(chunk)
            s.flush()
            wait = len(line) * args.char_ms / 1000 + (0 if last else args.enter_ms / 1000)
            if args.file and not last:
                print(f"  {line.decode('ascii', 'replace')}")
            time.sleep(wait)
        time.sleep(0.3)
    print(f"sent {len(payload)} characters to {args.port}: {data!r}" if len(payload) < 80
          else f"sent {len(payload)} characters to {args.port}")


if __name__ == "__main__":
    try:
        main()
    except serial.SerialException as e:
        sys.exit(f"Port error: {e}")
