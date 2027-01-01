#!/usr/bin/env python3
"""
q601a_mkimg.py - makes a 360 KB floppy disk image for the Epson Q601A (MS-DOS 2.11)
from files on a PC.

    python q601a_mkimg.py GAME.img file1 file2 ...       (files)
    python q601a_mkimg.py GAME.img C:\\path\\to\\folder    (all files in a folder)
    option: --label NAME  (disk label, max. 11 characters)

Root directory only (112 entries); 8.3 names are changed to CAPITAL letters.
Use the image with q601a_fdd.py (command: mount).
"""
import argparse, os, struct, sys, time

SEC, SPC, NF, SPF, RDE, TOTAL = 512, 2, 2, 2, 112, 720

# boot sector in the Epson format (360 KB BPB, media FD), without boot code
def boot_sector():
    b = bytearray(SEC)
    b[0:3] = b"\xe9\x1b\x00"
    b[3:11] = b"EPSON \x00\x01"
    b[11:28] = struct.pack("<HBHBHHBHHH", SEC, SPC, 1, NF, RDE, TOTAL, 0xFD, SPF, 9, 2)
    return b

def dos83(name):
    base, ext = os.path.splitext(os.path.basename(name))
    base = "".join(c for c in base.upper() if c.isalnum() or c in "$%'-_@~`!(){}^#&")[:8]
    ext = ext[1:].upper()[:3]
    if not base:
        raise ValueError(f"bad file name: {name}")
    return base.ljust(8).encode("ascii") + ext.ljust(3).encode("ascii")

def dosdt(t):
    lt = time.localtime(t)
    y = max(lt.tm_year, 1980)
    return ((lt.tm_hour << 11) | (lt.tm_min << 5) | (lt.tm_sec // 2),
            ((y - 1980) << 9) | (lt.tm_mon << 5) | lt.tm_mday)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("sources", nargs="+")
    ap.add_argument("--label", default="")
    a = ap.parse_args()

    files = []
    for s in a.sources:
        if os.path.isdir(s):
            files += [os.path.join(s, f) for f in sorted(os.listdir(s)) if os.path.isfile(os.path.join(s, f))]
        else:
            files.append(s)

    img = bytearray(TOTAL * SEC)
    img[0:SEC] = boot_sector()
    root_start = 1 + NF * SPF
    data_start = root_start + RDE * 32 // SEC
    nclus = (TOTAL - data_start) // SPC
    fat = [0] * (nclus + 2)
    fat[0], fat[1] = 0xFFD, 0xFFF
    root = bytearray(RDE * 32)
    ent, nxt, CL = 0, 2, SEC * SPC
    if a.label:
        root[0:11] = a.label.upper()[:11].ljust(11).encode("ascii"); root[11] = 0x08; ent = 1
    seen = set()
    for f in files:
        n83 = dos83(f)
        if n83 in seen:
            sys.exit(f"duplicate 8.3 name: {n83.decode()} ({f})")
        seen.add(n83)
        data = open(f, "rb").read()
        nc = (len(data) + CL - 1) // CL
        if nxt + nc > nclus + 2:
            sys.exit(f"not enough space on the disk for {f}")
        if ent >= RDE:
            sys.exit("too many files (max. 112)")
        first = nxt if nc else 0
        for i in range(nc):
            c = nxt + i
            fat[c] = 0xFFF if i == nc - 1 else c + 1
            off = (data_start + (c - 2) * SPC) * SEC
            chunk = data[i * CL:(i + 1) * CL]
            img[off:off + len(chunk)] = chunk
        nxt += nc
        t, d = dosdt(os.path.getmtime(f))
        root[ent * 32:(ent + 1) * 32] = n83 + b"\x20" + bytes(10) + struct.pack("<HHHI", t, d, first, len(data))
        ent += 1
        print(f"  {n83[:8].decode().strip()}.{n83[8:].decode().strip():3} {len(data):7}")
    fb = bytearray(SPF * SEC)
    for i in range(0, len(fat), 2):
        x = fat[i]; y = fat[i + 1] if i + 1 < len(fat) else 0
        o = i * 3 // 2
        fb[o] = x & 0xFF; fb[o + 1] = ((x >> 8) & 0xF) | ((y & 0xF) << 4); fb[o + 2] = y >> 4
    for k in range(NF):
        img[(1 + k * SPF) * SEC:(1 + (k + 1) * SPF) * SEC] = fb
    img[root_start * SEC:root_start * SEC + len(root)] = root
    open(a.image, "wb").write(img)
    print(f"{a.image}: {ent - (1 if a.label else 0)} files, {(nclus + 2 - nxt) * CL} bytes free")

if __name__ == "__main__":
    main()
