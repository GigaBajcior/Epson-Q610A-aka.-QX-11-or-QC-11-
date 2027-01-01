#!/usr/bin/env python3
"""
mkscores.py - makes BLSCORE.DAT and BLSCORE.IDX for BlockOut with SAMPLE (made-up) high scores.

    python mkscores.py [folder] [seed]

File format (worked out from BL2.OVL):
  BLSCORE.DAT  tables of 262 bytes: WORD number of entries + 10 records of 26 bytes:
               name of 10 characters padded with dots + 0, DWORD score, date "MM-DD-YYYY" + 0
  BLSCORE.IDX  "05-26-89" + 0, then 12 bytes per table: width, length, depth,
               block set (0 FLAT, 1 BASIC, 2 EXTENDED) as WORDs, and a DWORD with the position
               of the table in DAT. Ascending order: depth, size, block set.
"""
import os, random, struct, sys

NAMES = ["Kasia", "Bartek", "Zenek", "Magda", "Wojtek", "Ola", "Tomek", "Iza", "Darek", "Ewa",
         "Robert", "Gosia", "Pawel", "Marta", "Leszek", "Ania"]
# (x, y, depth, block set): range of scores
LEVELS = {(5, 5, 10, 1): (1500, 9000),    # default setup
          (5, 5, 12, 0): (2500, 12000),   # Flat Fun
          (3, 3, 10, 1): (800, 5000),     # 3-D Mania
          (5, 5, 10, 2): (600, 4000)}     # Out of Control

def record(name, score, date):
    return name.encode("ascii")[:10].ljust(10, b".") + b"\0" + struct.pack("<I", score) + date.encode("ascii") + b"\0"

def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    rnd = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 11)
    names = rnd.sample(NAMES, 3 * len(LEVELS))
    dat, idx = b"", b"05-26-89\0"
    for lv in sorted(LEVELS, key=lambda v: (v[2], max(v[:2]), min(v[:2]), v[3])):
        scores = sorted((rnd.randint(*LEVELS[lv]) for _ in range(3)), reverse=True)
        recs = [record(names.pop(), s, "%02d-%02d-%d" % (rnd.randint(1, 12), rnd.randint(1, 28), rnd.randint(1990, 1993))) for s in scores]
        idx += struct.pack("<4HI", *lv, len(dat))
        dat += struct.pack("<H", 3) + b"".join(recs).ljust(260, b"\0")
        print("%dx%dx%d" % lv[:3], ("FLAT", "BASIC", "EXTENDED")[lv[3]], [(r[:10].decode().rstrip("."), struct.unpack("<I", r[11:15])[0], r[15:25].decode()) for r in recs])
    open(os.path.join(out, "BLSCORE.DAT"), "wb").write(dat)
    open(os.path.join(out, "BLSCORE.IDX"), "wb").write(idx)

if __name__ == "__main__":
    main()
