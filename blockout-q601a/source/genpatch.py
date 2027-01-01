#!/usr/bin/env python3
"""
genpatch.py - makes patches.inc (the patch tables for qxherc.asm) from the game files.

    python genpatch.py [folder with BL.EXE and BL2.OVL]

Needs ndisasm (part of NASM) on the PATH. The game files are only read, never changed.
Offsets are given in the program image, i.e. the file without its EXE header.

Each patch stores the original bytes. QXHERC checks all of them before it changes anything,
so a different version of the game is left alone.
"""
import os, re, subprocess, sys

def sites(d, dg, extra, starts):
    """d = image, dg = start of DGROUP, starts = offsets where instructions begin"""
    code = d[:dg]; P = []   # (offset, kind, new bytes, original bytes)
    def add(o, kind, payload=b'', expect=b''):
        assert d[o:o+len(expect)] == expect, (hex(o), expect, d[o:o+len(expect)])
        P.append((o, kind, payload, expect))
    # waiting for retrace -> RET (two routines), setting the card mode -> INT F1h
    for sig, rep in ((b'\x50\x52\xBA\xBA\x03\xEC\xA8\x80\x74\xF8\xEC\xA8\x80\x75\xFB\x5A\x58\xC3', b'\xC3'),
                     (b'\x50\x52\xBA\xBA\x03\xEC\xA8\x80\x75\xF8\xEC\xA8\x80\x74\xFB\x5A\x58\xC3', b'\xC3'),
                     (b'\x1E\x06\x50\x53\x51\xBA\xB8\x03\xEE\x8C\xD8\x8E\xC0\xBA\xB4\x03\xB9\x0C\x00', b'\xCD\xF1\xC3')):
        m = [x.start() for x in re.finditer(re.escape(sig), code)]; assert len(m) == 1, (sig, m)
        add(m[0], 'b', rep, sig[:5])
    # page flip (port 3B8h) -> INT F2h
    m = [x.start() for x in re.finditer(rb'\x8A\x87..\xBA\xB8\x03\xEE', code, re.S)]; assert len(m) == 1
    add(m[0]+4, 'b', b'\xCD\xF2\x90\x90', b'\xBA\xB8\x03\xEE')
    for x in re.finditer(rb'\xBA\xBF\x03\xEE', code): add(x.start(), 'b', b'\x90'*4, b'\xBA\xBF\x03\xEE')
    # speaker ports -> INT F3h..F6h
    for x in re.finditer(rb'\xE6[\x42\x43\x61]|\xE4\x61', code):
        if x.start() in starts:
            e = d[x.start():x.start()+2]
            add(x.start(), 'b', {b'\xE6\x42': b'\xCD\xF3', b'\xE4\x61': b'\xCD\xF4', b'\xE6\x61': b'\xCD\xF5', b'\xE6\x43': b'\xCD\xF6'}[e], e)
    # segments B000h / B800h in the code -> buffer
    for x in re.finditer(rb'[\xB8-\xBF]\x00[\xB0\xB8]|\xC7\x06..\x00[\xB0\xB8]|\x81\xC9\x00\xB0', code, re.S):
        o = x.start(); L = len(x.group()); w = o+L-2; v = d[w+1]
        if o not in starts: print('skipped (not an instruction)', hex(o)); continue
        if d[o] == 0x81: add(o+1, 'b', b'\xC1', b'\xC9')
        add(w, 'S' if v == 0xB0 else 'S8', b'', d[w:w+2])
    for x in extra: add(x[0], 'b', x[2] if len(x) > 2 else b'\x90'*len(x[1]), x[1])
    return P

def data(d, dg, offs):
    """segments B000h / B800h stored in the data"""
    P = []
    for o in offs:
        a = dg+o; v = d[a+1]; assert d[a] == 0 and v in (0xB0, 0xB8), hex(a)
        P.append((a, 'S' if v == 0xB0 else 'S8', b'', d[a:a+2]))
    return P

def image(path):
    """the program without the EXE header"""
    d = open(path, 'rb').read(); assert d[:2] == b'MZ', path
    return d[int.from_bytes(d[8:10], 'little')*16:]

def instruction_starts(img):
    o = subprocess.run(['ndisasm', '-b16', '-'], input=img, capture_output=True, check=True).stdout.decode()
    return {int(l[:8], 16) for l in o.splitlines() if l[:8].strip() and l[0] != ' '}

def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else '.'
    out = []
    for name, f, dg, extra, doffs in (
      ('exe', 'BL.EXE', 0xE060, [(0x8006, b'\xEE'), (0x8008, b'\xEC'), (0x800D, b'\xEE'), (0x8014, b'\xEC'), (0x8019, b'\xEE'),  # CGA test
         # intro calls missing from this copy of the game (9 x NOP): logo 0E9A and title screen 0F20
         (0x42B, b'\x90'*3, b'\xE8\x6C\x0A'), (0x42E, b'\x90'*3, b'\xCD\xF8\x90'),   # after the logo: INT F8h turns the sound on
         (0x431, b'\x90'*3, b'\xE8\xEC\x0A'),
         (0x114D, b'\x83\xFF\x03', b'\xCD\xF9\x90')],   # end of the credit box loop: INT F9h
         [0x1FB1, 0x1FB3, 0x1FB9, 0x1FBB, 0x2B4A]),
      ('ovl', 'BL2.OVL', 0xF000, [(0x37D3, b'\x8B\x3E\xC1\x40', b'\xCD\xF7\x90\x90')],   # block put into the pit -> INT F7h
         [0x297F, 0x2981, 0x2987, 0x2989, 0x30A4])):
        d = image(os.path.join(folder, f))
        P = sites(d, dg, extra, instruction_starts(d)) + data(d, dg, doffs)
        P.sort()
        print(f, len(P), 'patches')
        out.append(f'tab_{name}:')
        for o, kind, pay, exp in P:
            seg, off = o >> 4, o & 15
            t = {'b': 1, 'S': 2, 'S8': 3}[kind]
            exb = ','.join(f'0x{b:02X}' for b in exp)
            if t == 1:
                pb = ','.join(f'0x{b:02X}' for b in pay)
                out.append(f'  db 1\n  dw 0x{seg:04X}\n  db 0x{off:X},{len(exp)},{exb},{len(pay)},{pb}')
            else:
                out.append(f'  db {t}\n  dw 0x{seg:04X}\n  db 0x{off:X},2,{exb}')
        out.append('  db 0')
    open('patches.inc', 'w', newline='\n').write('\n'.join(out) + '\n')

if __name__ == '__main__':
    main()
