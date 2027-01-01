#!/usr/bin/env python3
"""
build.py - builds the BlockOut disk for the Epson Q601A from source.

    python build.py [OUTPUT.img]

Takes the original game files from ../BLOCKOUT_Q601A.img, makes the patch tables (genpatch.py),
assembles QXHERC.COM and EXTBOOT.COM, makes the sample high scores and puts it all on a new disk
image (default: build/BLOCKOUT_Q601A.img). Needs NASM (nasm and ndisasm) on the PATH.
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGE = os.path.join(HERE, '..', 'BLOCKOUT_Q601A.img')
MKIMG = os.path.join(HERE, '..', '..', 'floppy-emulator-q601a', 'q601a_mkimg.py')
GAME = ['BL.EXE', 'BL2.OVL', 'BLOCKOUT.SET', 'FONTS_M.LBM', 'LOGO_M.LBM', 'PANEL_M.LBM', 'TITLE_M.LBM']

def read_image(path):
    """files in the root directory of a FAT12 disk image"""
    d = open(path, 'rb').read(); w = lambda o: int.from_bytes(d[o:o+2], 'little')
    bps, spc, res, nf, nr, spf = w(11), d[13], w(14), d[16], w(17), w(22)
    fat = d[res*bps:]; root = (res + nf*spf)*bps; data = root + nr*32; files = {}
    for i in range(nr):
        e = d[root+i*32:root+i*32+32]
        if e[0] in (0, 0xE5) or e[11] & 8: continue
        c = int.from_bytes(e[26:28], 'little'); size = int.from_bytes(e[28:32], 'little'); b = b''
        while 2 <= c < 0xFF8:
            b += d[data+(c-2)*spc*bps:data+(c-1)*spc*bps]
            v = int.from_bytes(fat[c*3//2:c*3//2+2], 'little'); c = v >> 4 if c & 1 else v & 0xFFF
        files[(e[:8].decode().strip() + '.' + e[8:11].decode().strip())] = b[:size]
    return files

def main():
    out = os.path.join(HERE, 'build'); os.makedirs(out, exist_ok=True)
    img = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(out, 'BLOCKOUT_Q601A.img')
    files = read_image(IMAGE)
    for n in GAME: open(os.path.join(out, n), 'wb').write(files[n])
    run = lambda *a: subprocess.run(a, cwd=HERE, check=True)
    run(sys.executable, 'genpatch.py', out)
    run('nasm', '-f', 'bin', '-o', os.path.join(out, 'QXHERC.COM'), 'qxherc.asm')
    run('nasm', '-f', 'bin', '-o', os.path.join(out, 'EXTBOOT.COM'), 'extboot.asm')
    run(sys.executable, 'mkscores.py', out)
    b = lambda *n: [os.path.join(out, x) for x in n]
    run(sys.executable, MKIMG, img, 'CONFIG.SYS', 'AUTOEXEC.BAT', *b('QXHERC.COM', 'BL.EXE', 'BL2.OVL', 'BLOCKOUT.SET',
        'BLSCORE.DAT', 'BLSCORE.IDX', 'FONTS_M.LBM', 'LOGO_M.LBM', 'PANEL_M.LBM', 'TITLE_M.LBM'),
        'BLOCKOUT.BAT', *b('EXTBOOT.COM'), '--label', 'BLOCKOUT')

if __name__ == '__main__':
    main()
