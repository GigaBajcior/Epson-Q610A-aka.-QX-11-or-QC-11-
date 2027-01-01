#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
q601a_fdd.py - external floppy drive emulator (serial port) for the
Epson Q601A (also known as QX-11, QC-11 and Abacus).

The protocol was worked out by disassembling the BIOS (ROM "ROMID", M25141CA,
INT 40h handler, F107:2776 onwards). The key facts:

  * port: the built-in RS-232 of the Q601A, 38400 bps, 8N1 (BIOS sets mode 0x1A)
  * protocol: Epson EPSP (as in TF-20/PF-10), computer ID = 0x25,
    disk units 0x31 (drives 1,2) and 0x32 (drives 1,2)
  * BIOS disks 2..5 = "1st..4th External Disk" in SETUP; with the default CMOS
    settings they are drives C: D: E: F:
  * functions (not the same as in TF-20/PFBDK, so pxdisk does not work):
        0Dh  reset                         -> [status]
        6Bh  query (initialisation)        -> 2 bytes (stored by the BIOS)
        6Dh  query (initialisation)        -> 4 bytes; bytes 2-3 = max. number
                                              of 128 B blocks per operation
        76h  set mode (text=01)            -> [status]
        70h  read sectors into the buffer  -> [sector_count, status]
        73h  get a 128 B block from buffer -> 128 bytes of data
        74h  put a 128 B block into buffer -> [status]
        71h  write the buffer to disk      -> [sector_count, status]
        75h  format a track                -> [status]
    70h/71h parameters: drive(1/2), head, track, sector, count, 01,
                        N, EOT, GPL, DTL  (N, EOT, ... from the INT 1Eh table)
    error codes: F9 not ready, F8 seek, F7/FA/FB CRC/read/write,
                 F6 sector not found, FD write protected

Requires: Python 3.7+, pyserial  (pip install pyserial)
"""

import argparse
import os
import re
import struct
import sys
import threading
import time

__version__ = "1.0"

# --------------------------------------------------------------------------
# EPSP protocol constants
# --------------------------------------------------------------------------
SOH, STX, ETX, EOT, ENQ, ACK, NAK = 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x15
PS_SELECT = 0x31          # "select" character sent after EOT
DEFAULT_MASTER_ID = 0x25  # Q601A (BIOS: mov byte [1B98h],25h)
UNIT_IDS = (0x31, 0x32)

FN_RESET = 0x0D
FN_QUERY_6B = 0x6B
FN_QUERY_6D = 0x6D
FN_MODE_76 = 0x76
FN_READ = 0x70
FN_WRITE = 0x71
FN_GET_BLOCK = 0x73
FN_PUT_BLOCK = 0x74
FN_FORMAT = 0x75

FN_NAMES = {
    FN_RESET: "RESET", FN_QUERY_6B: "QUERY6B", FN_QUERY_6D: "QUERY6D",
    FN_MODE_76: "MODE76", FN_READ: "READ", FN_WRITE: "WRITE",
    FN_GET_BLOCK: "GETBLK", FN_PUT_BLOCK: "PUTBLK", FN_FORMAT: "FORMAT",
}

ST_OK = 0x00
ST_NOT_READY = 0xF9   # -> BIOS 80h (timeout / not ready)
ST_SEEK = 0xF8        # -> BIOS 40h
ST_CRC = 0xF7         # -> BIOS 10h
ST_READ_ERR = 0xFA    # -> BIOS 10h
ST_WRITE_ERR = 0xFB   # -> BIOS 10h
ST_NOT_FOUND = 0xF6   # -> BIOS 04h
ST_WP = 0xFD          # -> BIOS 03h

BLOCK = 128

# known geometries of raw images (size -> cylinders, heads, sectors, bytes)
GEOMETRIES = {
    163840: (40, 1, 8, 512),
    184320: (40, 1, 9, 512),
    327680: (40, 2, 8, 512),
    368640: (40, 2, 9, 512),
    655360: (80, 2, 8, 512),
    737280: (80, 2, 9, 512),
    1228800: (80, 2, 15, 512),
    1474560: (80, 2, 18, 512),
}

# parameters of new (blank) FAT12 images for MS-DOS 2.11
#   kB: (cyl, heads, spt, media, sec/clust, root entries, sec/FAT)
NEW_FORMATS = {
    160: (40, 1, 8, 0xFE, 1, 64, 1),
    180: (40, 1, 9, 0xFC, 1, 64, 2),
    320: (40, 2, 8, 0xFF, 2, 112, 1),
    360: (40, 2, 9, 0xFD, 2, 112, 2),
    720: (80, 2, 9, 0xF9, 2, 112, 3),
}


def checksum(data):
    """EPSP checksum: a byte that makes the sum of all bytes = 0 (mod 256)."""
    return (-sum(data)) & 0xFF


def precise_sleep(sec):
    """Short pause; time.sleep() on Windows has a resolution of about 15 ms."""
    if sec <= 0:
        return
    if sec >= 0.02:
        time.sleep(sec)
        return
    end = time.perf_counter() + sec
    while time.perf_counter() < end:
        pass


def hexs(data, limit=48):
    data = bytes(data)
    s = " ".join("%02X" % b for b in data[:limit])
    if len(data) > limit:
        s += " ... (%d B)" % len(data)
    return s


# --------------------------------------------------------------------------
# logging
# --------------------------------------------------------------------------
class Log:
    def __init__(self):
        self.level = 1          # 0 = quiet, 1 = operations, 2 = packets, 3 = bytes
        self.file = None
        self.lock = threading.Lock()

    def _out(self, msg):
        line = time.strftime("%H:%M:%S ") + msg
        with self.lock:
            print(line, flush=True)
            if self.file:
                self.file.write(line + "\n")
                self.file.flush()

    def info(self, msg):
        if self.level >= 1:
            self._out(msg)

    def pkt(self, msg):
        if self.level >= 2:
            self._out("  " + msg)

    def byte(self, msg):
        if self.level >= 3:
            self._out("    " + msg)

    def always(self, msg):
        self._out(msg)


log = Log()


# --------------------------------------------------------------------------
# disk images
# --------------------------------------------------------------------------
class DiskError(Exception):
    pass


def load_imd(path):
    """Reads an ImageDisk image (.IMD); returns (bytes, cyl, heads, spt, secsize, comment)."""
    with open(path, "rb") as f:
        raw = f.read()
    end = raw.find(b"\x1a")
    if not raw.startswith(b"IMD") or end < 0:
        raise DiskError("not an IMD file")
    comment = raw[:end].decode("latin-1", "replace")
    p = end + 1
    tracks = {}
    max_c = max_h = max_s = 0
    secsize = None
    while p < len(raw):
        if p + 5 > len(raw):
            break
        mode, cyl, head, nsec, sz = raw[p:p + 5]
        p += 5
        size = 128 << sz
        smap = list(raw[p:p + nsec])
        p += nsec
        if head & 0x80:
            p += nsec   # cylinder map - ignored
        if head & 0x40:
            p += nsec   # head map - ignored
        h = head & 0x3F
        secs = {}
        for i in range(nsec):
            typ = raw[p]
            p += 1
            if typ == 0:
                data = None
            elif typ in (1, 3, 5, 7):
                data = raw[p:p + size]
                p += size
            elif typ in (2, 4, 6, 8):
                data = bytes([raw[p]]) * size
                p += 1
            else:
                raise DiskError("unknown sector type %d in the IMD file" % typ)
            secs[smap[i]] = data
        if nsec:
            if secsize is None:
                secsize = size
            elif size != secsize:
                raise DiskError("mixed sector sizes in the IMD file are not supported")
        tracks[(cyl, h)] = secs
        if any(v is not None for v in secs.values()):
            # empty tracks (e.g. 41, 42 added by ImageDisk) do not count
            max_c = max(max_c, cyl)
            max_h = max(max_h, h)
            max_s = max(max_s, max(secs.keys()))
    if secsize is None:
        raise DiskError("empty IMD image")
    cyls, heads, spt = max_c + 1, max_h + 1, max_s
    out = bytearray(b"\xE5" * (cyls * heads * spt * secsize))
    for (c, h), secs in tracks.items():
        for s, data in secs.items():
            if data is None or s < 1 or s > spt:
                continue
            off = ((c * heads + h) * spt + (s - 1)) * secsize
            out[off:off + secsize] = data
    return bytes(out), cyls, heads, spt, secsize, comment


class DiskImage:
    def __init__(self, path, readonly=False, geometry=None):
        self.path = os.path.abspath(path)
        self.readonly = readonly
        self.is_imd = path.lower().endswith(".imd")
        if self.is_imd:
            data, c, h, s, ss, _ = load_imd(path)
            self.data = bytearray(data)
            self.cyls, self.heads, self.spt, self.secsize = c, h, s, ss
            self.readonly = True   # writing to IMD is not supported - use "convert"
        else:
            with open(path, "rb") as f:
                self.data = bytearray(f.read())
            if geometry:
                self.cyls, self.heads, self.spt, self.secsize = geometry
            elif len(self.data) in GEOMETRIES:
                self.cyls, self.heads, self.spt, self.secsize = GEOMETRIES[len(self.data)]
            else:
                # unknown size: assume 2 heads, 9 sectors of 512 B
                self.heads, self.spt, self.secsize = 2, 9, 512
                self.cyls = max(1, (len(self.data) + 9215) // 9216)
                log.always("WARNING: unknown image size %s (%d B), assuming %dx%dx%d"
                           % (path, len(self.data), self.cyls, self.heads, self.spt))
            if not os.access(path, os.W_OK):
                self.readonly = True
        self.lock = threading.Lock()

    def describe(self):
        return "%s  [%d cyl x %d heads x %d sect x %d B]%s" % (
            self.path, self.cyls, self.heads, self.spt, self.secsize,
            "  (read-only)" if self.readonly else "")

    def _offset(self, cyl, head, sector, secsize):
        if secsize != self.secsize:
            raise DiskError(ST_NOT_FOUND)
        if head >= self.heads or cyl >= self.cyls or sector < 1 or sector > self.spt:
            raise DiskError(ST_NOT_FOUND)
        return ((cyl * self.heads + head) * self.spt + (sector - 1)) * self.secsize

    def _walk(self, cyl, head, sector, count):
        """Successive sector addresses; after the last sector of a track it moves on
        to the next head / cylinder (like multi-track on the uPD765)."""
        for _ in range(count):
            yield cyl, head, sector
            sector += 1
            if sector > self.spt:
                sector = 1
                head += 1
                if head >= self.heads:
                    head = 0
                    cyl += 1

    def read(self, cyl, head, sector, count, secsize):
        out = bytearray()
        with self.lock:
            for c, h, s in self._walk(cyl, head, sector, count):
                try:
                    off = self._offset(c, h, s, secsize)
                except DiskError as e:
                    return bytes(out), e.args[0]
                chunk = self.data[off:off + secsize]
                if len(chunk) < secsize:
                    chunk = bytes(chunk) + b"\xE5" * (secsize - len(chunk))
                out += chunk
        return bytes(out), ST_OK

    def write(self, cyl, head, sector, count, secsize, data):
        if self.readonly:
            return 0, ST_WP
        done = 0
        with self.lock:
            for c, h, s in self._walk(cyl, head, sector, count):
                try:
                    off = self._offset(c, h, s, secsize)
                except DiskError as e:
                    self._flush()
                    return done, e.args[0]
                chunk = data[done * secsize:(done + 1) * secsize]
                chunk = bytes(chunk) + b"\x00" * (secsize - len(chunk))
                if off + secsize > len(self.data):
                    self.data.extend(b"\xE5" * (off + secsize - len(self.data)))
                self.data[off:off + secsize] = chunk
                done += 1
            self._flush()
        return done, ST_OK

    def format_track(self, cyl, head, secsize, ids, fill):
        if self.readonly:
            return ST_WP
        with self.lock:
            for (c, h, r, n) in ids:
                try:
                    off = self._offset(cyl, head, r, 128 << n)
                except DiskError:
                    continue   # sector outside the image geometry - skipped
                if off + self.secsize > len(self.data):
                    self.data.extend(b"\xE5" * (off + self.secsize - len(self.data)))
                self.data[off:off + self.secsize] = bytes([fill]) * self.secsize
            self._flush()
        return ST_OK

    def _flush(self):
        # write-through: every change goes to the file at once
        with open(self.path, "r+b") as f:
            f.write(self.data)
            f.flush()


def create_image(path, kb=360, label=None):
    if kb not in NEW_FORMATS:
        raise DiskError("supported sizes: %s KB" % ", ".join(map(str, sorted(NEW_FORMATS))))
    if os.path.exists(path):
        raise DiskError("file %s already exists" % path)
    cyls, heads, spt, media, spc, root, spf = NEW_FORMATS[kb]
    total = cyls * heads * spt
    img = bytearray(total * 512)
    bs = bytearray(512)
    bs[0:3] = b"\xEB\x34\x90"
    bs[3:11] = b"QX11EMU "
    struct.pack_into("<HBHBHHBHHHH", bs, 11,
                     512, spc, 1, 2, root, total, media, spf, spt, heads, 0)
    # minimal code: "not a system disk" message + endless loop
    code = (b"\xFA\x33\xC0\x8E\xD0\xBC\x00\x7C\xFB\x0E\x1F\xBE\x50\x7C"
            b"\xAC\x0A\xC0\x74\x06\xB4\x0E\xCD\x10\xEB\xF5\xEB\xFE")
    bs[0x36:0x36 + len(code)] = code
    msg = b"Not a system disk\r\n\x00"
    bs[0x50:0x50 + len(msg)] = msg
    bs[510:512] = b"\x55\xAA"
    img[0:512] = bs
    for i in range(2):
        off = (1 + i * spf) * 512
        img[off:off + 3] = bytes([media, 0xFF, 0xFF])
    if label:
        off = (1 + 2 * spf) * 512
        name = label.upper().encode("ascii", "replace")[:11].ljust(11)
        img[off:off + 11] = name
        img[off + 11] = 0x08
    with open(path, "wb") as f:
        f.write(img)


# --------------------------------------------------------------------------
# transport (serial port)
# --------------------------------------------------------------------------
class SerialTransport:
    def __init__(self, port, baud):
        try:
            import serial
        except ImportError:
            print("The pyserial module is missing. Install it with:  pip install pyserial")
            sys.exit(1)
        self.ser = serial.Serial(port, baud, bytesize=8, parity="N", stopbits=1,
                                 timeout=0.05, write_timeout=2, xonxoff=False,
                                 rtscts=False, dsrdtr=False)
        try:
            self.ser.dtr = True
            self.ser.rts = True
        except Exception:
            pass
        self._set_low_latency()

    def _set_low_latency(self):
        # On Linux ASYNC_LOW_LATENCY can be enabled; on Windows it has to be done
        # in Device Manager (FTDI: Latency Timer = 1 ms).
        try:
            self.ser.set_low_latency_mode(True)
        except Exception:
            pass

    def read_byte(self, timeout):
        deadline = time.monotonic() + timeout
        while True:
            b = self.ser.read(1)
            if b:
                return b[0]
            if time.monotonic() >= deadline:
                return None

    def write(self, data):
        self.ser.write(bytes(data))
        self.ser.flush()

    def reset_input(self):
        self.ser.reset_input_buffer()

    def close(self):
        self.ser.close()


# --------------------------------------------------------------------------
# disk unit emulator
# --------------------------------------------------------------------------
class Unit:
    """One EPSP unit (0x31 or 0x32) with two drives and a buffer."""

    def __init__(self, uid):
        self.uid = uid
        self.rbuf = b""
        self.wbuf = bytearray()


class Emulator:
    def __init__(self, transport, args):
        self.t = transport
        self.args = args
        self.master_id = args.master_id
        self.drives = [None, None, None, None]   # BIOS disks 2..5 (C: D: E: F:)
        self.units = {uid: Unit(uid) for uid in UNIT_IDS}
        self.running = True
        self.stats = {"cmds": 0, "errors": 0, "rd": 0, "wr": 0}

    # ---- image management ----
    def mount(self, n, path, readonly=False):
        img = DiskImage(path, readonly=readonly)
        self.drives[n] = img
        log.always("Drive %d (%s:) <- %s" % (n + 1, "CDEF"[n], img.describe()))

    def unmount(self, n):
        self.drives[n] = None
        log.always("Drive %d (%s:) unmounted" % (n + 1, "CDEF"[n]))

    def drive_index(self, uid, drv):
        return (uid - 0x31) * 2 + (drv - 1)

    def unit_active(self, uid):
        if self.args.all_units:
            return True
        i = (uid - 0x31) * 2
        return self.drives[i] is not None or self.drives[i + 1] is not None

    # ---- low level ----
    def rx(self, timeout=None):
        if timeout is None:
            timeout = self.args.timeout
        b = self.t.read_byte(timeout)
        if b is not None:
            log.byte("<- %02X" % b)
        return b

    def tx(self, data):
        data = bytes(data)
        log.byte("-> " + hexs(data, 200))
        self.t.write(data)

    def rx_n(self, n, timeout=None):
        out = bytearray()
        for _ in range(n):
            b = self.rx(timeout)
            if b is None:
                return None
            out.append(b)
        return bytes(out)

    # ---- main loop ----
    def run(self):
        log.always("Emulator ready, waiting for the Q601A ...")
        b = None
        while self.running:
            if b is None:
                b = self.rx(0.2)
                if b is None:
                    continue
            if b == EOT:
                b = self.session()
            else:
                log.byte("   (ignored %02X)" % b)
                b = None

    def session(self):
        """Called after EOT. Returns the byte that broke the session (or None)."""
        b = self.rx()
        if b != PS_SELECT:
            return b
        hdr = self.rx_n(2)
        if hdr is None:
            return None
        did, sid = hdr
        b = self.rx()
        if b != ENQ:
            return b
        if did not in self.units or not self.unit_active(did):
            log.pkt("select %02X from %02X - not my unit, staying silent" % (did, sid))
            return None
        log.pkt("select %02X from %02X -> ACK" % (did, sid))
        self.tx([ACK])

        # --- header from the master ---
        while True:
            b = self.rx()
            if b is None:
                log.info("! no header after select")
                return None
            if b == ENQ:
                self.tx([ACK])
                continue
            if b == EOT:
                return EOT
            if b != SOH:
                continue
            h = self.rx_n(6)
            if h is None:
                return None
            if checksum(bytes([SOH]) + h[:5]) != h[5]:
                log.info("! bad header checksum %s -> NAK" % hexs(h))
                self.tx([NAK])
                continue
            fmt, hdid, hsid, fnc, siz = h[:5]
            self.tx([ACK])
            break
        log.pkt("hdr fmt=%02X did=%02X sid=%02X fnc=%02X siz=%02X" % (fmt, hdid, hsid, fnc, siz))

        # --- text from the master ---
        while True:
            b = self.rx()
            if b is None:
                log.info("! no text (fnc %02X)" % fnc)
                return None
            if b == ENQ:
                self.tx([ACK])
                continue
            if b == EOT:
                return EOT
            if b == SOH:            # the master repeated the header
                h = self.rx_n(6)
                if h is None:
                    return None
                if checksum(bytes([SOH]) + h[:5]) == h[5]:
                    fmt, hdid, hsid, fnc, siz = h[:5]
                    self.tx([ACK])
                else:
                    self.tx([NAK])
                continue
            if b != STX:
                continue
            body = self.rx_n(siz + 1 + 2)
            if body is None:
                log.info("! incomplete text (fnc %02X)" % fnc)
                return None
            text, etx, cks = body[:siz + 1], body[siz + 1], body[siz + 2]
            if checksum(bytes([STX]) + text + bytes([etx])) != cks:
                log.info("! bad text checksum -> NAK")
                self.tx([NAK])
                continue
            self.tx([ACK])
            break
        log.pkt("txt " + hexs(text))

        # --- the master ends with EOT ---
        while True:
            b = self.rx()
            if b is None:
                log.info("! no EOT after the text (continuing)")
                break
            if b == ENQ:
                self.tx([ACK])
                continue
            if b == EOT:
                break
            if b == STX:   # the master missed the ACK and repeats the text
                body = self.rx_n(siz + 1 + 2)
                self.tx([ACK])
                continue

        # --- execute and reply ---
        self.stats["cmds"] += 1
        try:
            reply = self.execute(hdid, fnc, text)
        except Exception as e:   # do not let an error kill the emulator
            log.always("Internal ERROR in fnc %02X: %r" % (fnc, e))
            reply = bytes([0, ST_NOT_READY])
        return self.respond(hdid, hsid, fnc, reply)

    def respond(self, did, sid, fnc, data):
        data = bytes(data) if data else b"\x00"
        if len(data) > 256:
            data = data[:256]
        hdr = bytes([SOH, 0x01, sid, did, fnc, len(data) - 1])
        hdr += bytes([checksum(hdr)])
        txt = bytes([STX]) + data + bytes([ETX])
        txt += bytes([checksum(txt)])
        if self.args.reply_delay:
            time.sleep(self.args.reply_delay)
        # header
        for attempt in range(4):
            # The BIOS disables interrupts only after it has received SOH
            # (F107:2F03), so pause briefly after the first byte; otherwise it
            # could lose the next bytes while serving the timer interrupt.
            self.tx(hdr[:1])
            precise_sleep(self.args.soh_delay)
            self.tx(hdr[1:])
            b = self.wait_for((ACK, NAK, EOT))
            if b == ACK:
                break
            log.info("! header not acknowledged (%s), retrying" %
                     ("timeout" if b is None else "%02X" % b))
            if b == EOT:
                return EOT
        else:
            self.stats["errors"] += 1
            return None
        # text
        for attempt in range(4):
            self.tx(txt)
            b = self.wait_for((ACK, NAK, EOT))
            if b == ACK:
                break
            log.info("! text not acknowledged (%s), retrying" %
                     ("timeout" if b is None else "%02X" % b))
            if b == EOT:
                return EOT
        else:
            self.stats["errors"] += 1
            return None
        self.tx([EOT])
        log.pkt("reply fnc=%02X: %s" % (fnc, hexs(data)))
        return None

    def wait_for(self, accepted):
        deadline = time.monotonic() + self.args.timeout * 4
        while time.monotonic() < deadline:
            b = self.rx(0.05)
            if b is None:
                continue
            if b in accepted:
                return b
        return None

    # ---- disk functions ----
    def execute(self, uid, fnc, text):
        unit = self.units[uid]
        name = FN_NAMES.get(fnc, "FN%02X" % fnc)

        if fnc == FN_RESET:
            unit.rbuf = b""
            unit.wbuf = bytearray()
            log.pkt("[%02X] reset" % uid)
            return [ST_OK]

        if fnc == FN_QUERY_6B:
            return list(self.args.reply_6b)

        if fnc == FN_QUERY_6D:
            mb = self.args.max_blocks
            return [0x00, 0x00, mb & 0xFF, 0x00]

        if fnc == FN_MODE_76:
            return [ST_OK]

        if fnc == FN_GET_BLOCK:
            idx = text[0]
            blk = unit.rbuf[idx * BLOCK:(idx + 1) * BLOCK]
            if len(blk) < BLOCK:
                blk = bytes(blk) + b"\x00" * (BLOCK - len(blk))
            return blk

        if fnc == FN_PUT_BLOCK:
            idx = text[0]
            data = text[1:1 + BLOCK]
            need = (idx + 1) * BLOCK
            if len(unit.wbuf) < need:
                unit.wbuf.extend(b"\x00" * (need - len(unit.wbuf)))
            unit.wbuf[idx * BLOCK:idx * BLOCK + len(data)] = data
            return [ST_OK]

        if fnc in (FN_READ, FN_WRITE):
            if len(text) < 7:
                return [0, ST_NOT_READY]
            drv, head, cyl, sec, cnt = text[0:5]
            n = text[6] if len(text) > 6 else 2
            secsize = 128 << (n & 7)
            sec_num = sec & 0x3F
            cyl |= (sec & 0xC0) << 2
            di = self.drive_index(uid, drv) if drv in (1, 2) else -1
            letter = "CDEF"[di] if 0 <= di < 4 else "?"
            img = self.drives[di] if 0 <= di < 4 else None
            if img is None:
                log.info("%s %s: no disk" % (name, letter))
                return [0, ST_NOT_READY]
            if fnc == FN_READ:
                data, st = img.read(cyl, head, sec_num, cnt, secsize)
                unit.rbuf = data
                got = len(data) // secsize
                self.stats["rd"] += got
                log.info("READ  %s: c=%d h=%d s=%d n=%d (%d B)%s" % (
                    letter, cyl, head, sec_num, cnt, secsize,
                    "" if st == ST_OK else "  -> ERROR %02X after %d sect." % (st, got)))
                return [got if st != ST_OK else cnt, st]
            else:
                data = bytes(unit.wbuf[:cnt * secsize])
                done, st = img.write(cyl, head, sec_num, cnt, secsize, data)
                unit.wbuf = bytearray()
                self.stats["wr"] += done
                log.info("WRITE %s: c=%d h=%d s=%d n=%d (%d B)%s" % (
                    letter, cyl, head, sec_num, cnt, secsize,
                    "" if st == ST_OK else "  -> ERROR %02X" % st))
                return [done if st != ST_OK else cnt, st]

        if fnc == FN_FORMAT:
            if len(text) < 9:
                return [ST_NOT_READY]
            drv, head, cyl, n, eot, gap, fill = text[0:7]
            ids = []
            raw = text[9:]
            for i in range(0, min(len(raw), eot * 4) - 3, 4):
                ids.append(tuple(raw[i:i + 4]))
            di = self.drive_index(uid, drv) if drv in (1, 2) else -1
            img = self.drives[di] if 0 <= di < 4 else None
            if img is None:
                log.info("FORMAT: no disk")
                return [ST_NOT_READY]
            st = img.format_track(cyl, head, 128 << (n & 7), ids, fill)
            log.info("FORMAT %s: c=%d h=%d (%d sect.)%s" % (
                "CDEF"[di], cyl, head, len(ids), "" if st == ST_OK else " -> %02X" % st))
            return [st]

        log.always("Unknown function %02X (text %s) - replying 00" % (fnc, hexs(text)))
        return [ST_OK]


# --------------------------------------------------------------------------
# helper modes
# --------------------------------------------------------------------------
def monitor_mode(args):
    t = SerialTransport(args.port, args.baud)
    log.always("Monitor %s @ %d - shows every byte received (Ctrl+C to stop)"
               % (args.port, args.baud))
    line = []
    last = time.monotonic()
    try:
        while True:
            b = t.read_byte(0.2)
            now = time.monotonic()
            if b is None:
                if line and now - last > 0.2:
                    log.always(hexs(line, 400))
                    line = []
                continue
            line.append(b)
            last = now
            if len(line) >= 32:
                log.always(hexs(line, 400))
                line = []
    except KeyboardInterrupt:
        pass
    t.close()


def scan_mode(args):
    """Tries different speeds, looking for the select sequence: 04 31 3x 25 05."""
    rates = [38400, 19200, 9600, 4800, 2400, 1200, 600, 300]
    log.always("Looking for the speed. On the Q601A keep repeating e.g. DIR C: ...")
    for r in rates:
        t = SerialTransport(args.port, r)
        log.always("  %d bps ..." % r)
        buf = bytearray()
        end = time.monotonic() + args.scan_time
        while time.monotonic() < end:
            b = t.read_byte(0.1)
            if b is not None:
                buf.append(b)
                if (len(buf) >= 5 and buf[-5] == EOT and buf[-4] == PS_SELECT
                        and buf[-3] in UNIT_IDS and buf[-1] == ENQ):
                    log.always("FOUND: %d bps, computer ID = %02X" % (r, buf[-2]))
                    t.close()
                    return
        log.always("     received %d B: %s" % (len(buf), hexs(buf, 24)))
        t.close()
    log.always("No EPSP sequence found. Check the cable (null modem) and SETUP.")


def convert_imd(src, dst):
    data, c, h, s, ss, comment = load_imd(src)
    if os.path.exists(dst):
        raise DiskError("file %s already exists" % dst)
    with open(dst, "wb") as f:
        f.write(data)
    log.always("Saved %s (%d cyl x %d heads x %d sect x %d B)" % (dst, c, h, s, ss))
    if comment.strip():
        log.always("IMD comment: " + comment.strip().splitlines()[0])


# --------------------------------------------------------------------------
# console
# --------------------------------------------------------------------------
HELP = """Commands:
  ls                       - list the drives
  mount N file [ro]        - put an image in drive N (1..4 = C: D: E: F:)
  umount N                 - remove the image
  wp N on|off              - write protection
  new file [160|180|320|360|720] [label]  - create a blank formatted image
  convert file.imd file.img               - convert IMD to IMG
  log 0|1|2|3              - message level (2 = packets, 3 = bytes)
  stat                     - statistics
  help                     - this help
  quit                     - exit
"""


def console(emu):
    while emu.running:
        try:
            line = input()
        except (EOFError, KeyboardInterrupt):
            emu.running = False
            break
        # put paths with spaces in quotes; the Windows '\' is left as it is
        parts = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', line)]
        if not parts:
            continue
        cmd, a = parts[0].lower(), parts[1:]
        try:
            if cmd in ("q", "quit", "exit"):
                emu.running = False
            elif cmd in ("h", "help", "?"):
                print(HELP)
            elif cmd in ("ls", "list"):
                for i, d in enumerate(emu.drives):
                    print("  %d (%s:)  %s" % (i + 1, "CDEF"[i], d.describe() if d else "-- empty --"))
            elif cmd == "mount":
                n = int(a[0]) - 1
                emu.mount(n, a[1], readonly=len(a) > 2 and a[2].lower() == "ro")
            elif cmd in ("umount", "unmount", "eject"):
                emu.unmount(int(a[0]) - 1)
            elif cmd == "wp":
                n = int(a[0]) - 1
                d = emu.drives[n]
                if d is None:
                    print("the drive is empty")
                elif d.is_imd and a[1].lower() == "off":
                    print("IMD images are read-only - use convert")
                else:
                    d.readonly = a[1].lower() == "on"
                    print(d.describe())
            elif cmd == "new":
                kb = int(a[1]) if len(a) > 1 else 360
                create_image(a[0], kb, a[2] if len(a) > 2 else None)
                print("created %s (%d KB)" % (a[0], kb))
            elif cmd == "convert":
                convert_imd(a[0], a[1])
            elif cmd == "log":
                log.level = int(a[0])
            elif cmd == "stat":
                print("  " + ", ".join("%s=%d" % kv for kv in emu.stats.items()))
            else:
                print("unknown command, type help")
        except (IndexError, ValueError):
            print("wrong arguments, type help")
        except (DiskError, OSError) as e:
            print("error: %s" % e)


def parse_hex_list(s):
    return bytes(int(x, 16) for x in s.replace(",", " ").split())


def main(argv=None):
    p = argparse.ArgumentParser(
        description="External floppy drive emulator for the Epson Q601A / QX-11 (EPSP, RS-232)")
    p.add_argument("port", nargs="?", help="serial port, e.g. COM3 or /dev/ttyUSB0")
    p.add_argument("-1", "--c", dest="d1", metavar="IMAGE", help="image for drive 1 (C:)")
    p.add_argument("-2", "--d", dest="d2", metavar="IMAGE", help="image for drive 2 (D:)")
    p.add_argument("-3", "--e", dest="d3", metavar="IMAGE", help="image for drive 3 (E:)")
    p.add_argument("-4", "--f", dest="d4", metavar="IMAGE", help="image for drive 4 (F:)")
    p.add_argument("--ro", action="store_true", help="make all images read-only")
    p.add_argument("-b", "--baud", type=int, default=38400, help="speed (default 38400)")
    p.add_argument("-v", "--verbose", type=int, default=1, help="message level 0..3")
    p.add_argument("--logfile", help="append the log to a file")
    p.add_argument("--timeout", type=float, default=0.5,
                   help="how long to wait for a byte from the Q601A [s]")
    p.add_argument("--soh-delay", type=float, default=0.001,
                   help="pause after the SOH byte of a reply [s] (default 0.001)")
    p.add_argument("--reply-delay", type=float, default=0.0,
                   help="pause before a reply [s]")
    p.add_argument("--max-blocks", type=lambda x: int(x, 0), default=0x80,
                   help="reply to 6Dh: max. 128 B blocks per operation (default 0x80)")
    p.add_argument("--reply-6b", type=parse_hex_list, default=b"\x00\x00",
                   help="reply to 6Bh (hex), default '00 00'")
    p.add_argument("--master-id", type=lambda x: int(x, 0), default=DEFAULT_MASTER_ID)
    p.add_argument("--all-units", action="store_true",
                   help="answer for both units even without images")
    p.add_argument("--monitor", action="store_true", help="only show the received bytes")
    p.add_argument("--scan", action="store_true", help="look for the transmission speed")
    p.add_argument("--scan-time", type=float, default=6.0)
    p.add_argument("--new", nargs="+", metavar=("FILE", "KB"),
                   help="create a blank image (160/180/320/360/720 KB) and exit")
    p.add_argument("--convert", nargs=2, metavar=("IMD", "IMG"), help="convert IMD to IMG")
    p.add_argument("--no-console", action="store_true", help="no command console")
    args = p.parse_args(argv)

    log.level = args.verbose
    if args.logfile:
        log.file = open(args.logfile, "a", encoding="utf-8")

    try:
        if args.new:
            kb = int(args.new[1]) if len(args.new) > 1 else 360
            create_image(args.new[0], kb)
            log.always("Created %s (%d KB)" % (args.new[0], kb))
            return 0
        if args.convert:
            convert_imd(*args.convert)
            return 0
    except DiskError as e:
        log.always("error: %s" % e)
        return 1

    if not args.port:
        p.print_help()
        return 1
    if args.monitor:
        monitor_mode(args)
        return 0
    if args.scan:
        scan_mode(args)
        return 0

    transport = SerialTransport(args.port, args.baud)
    emu = Emulator(transport, args)
    for i, path in enumerate((args.d1, args.d2, args.d3, args.d4)):
        if path:
            try:
                emu.mount(i, path, readonly=args.ro)
            except (DiskError, OSError) as e:
                log.always("Cannot mount %s: %s" % (path, e))
    log.always("Q601A floppy drive emulator %s, port %s @ %d bps 8N1. Type 'help'."
               % (__version__, args.port, args.baud))

    th = threading.Thread(target=emu.run, daemon=True)
    th.start()
    try:
        if args.no_console:
            while emu.running:
                time.sleep(0.5)
        else:
            console(emu)
    except KeyboardInterrupt:
        pass
    emu.running = False
    th.join(1.0)
    transport.close()
    log.always("Finished.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
