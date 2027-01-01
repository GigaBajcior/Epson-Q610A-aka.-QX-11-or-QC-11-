/*
 * q601a_ps2_kbd.ino  -  PS/2 keyboard adapter for the Epson Q601A (QX-11)
 *
 * Based on an analysis of the BIOS (ROM M25141CA):
 *   - the keyboard is connected to a serial port in the gate array (I/O ports 0Ch/0Dh)
 *   - the keyboard sends 1 byte of "raw key code" (key presses only; the keyboard does
 *     the auto-repeat). Modifiers send a press code (odd) and a release code (even):
 *         84/85 right Shift   86/87 left Shift   88/89 Alt   8A/8B Ctrl
 *         8C/8D Alt2 (GRPH)   8E/8F Ctrl2
 *   - the computer sends to the keyboard:
 *         E0h  during the self-test - it WAITS FOREVER for the answer 00h
 *              (or FFh, [modifier state 84..8F], 00h)  <- important!
 *         80h  initialisation (optional answer, ended with 00h)
 *         C0h  stop sending (the BIOS does this before a serial disk operation),
 *              C1h resume
 *         40h/41h  CAPS lamp off/on,  42h/43h  numeric mode,
 *         46h/47h  second lamp (KANA)
 *
 * MEASURED with a Saleae logic analyser on the original keyboard (31 Dec 2026):
 *   - both directions: 1200 bps, 8 bits, EVEN parity, 1 stop bit (8E1)
 *   - BOTH data lines are INVERTED on the connector: idle = 0 V, start bit = +5 V
 *       pin 3 (pink)    keyboard -> Q601A, open collector output (7406)
 *       pin 5 (white)   Q601A -> keyboard
 *       pin 4 (grey)    1200 Hz clock from the Q601A (the adapter does not need it)
 *       pin 1 (red) +5 V,  pin 2 (yellow) ground
 *   - original keyboard: answers E0h with FF 81, and 80h with 81 82 84 86 88 8A 8C 8E;
 *     auto-repeat after 500 ms, then every 50 ms (20/s).
 *   The adapter does NOT send 81h (it switches the BIOS to the table of a keyboard
 *   without a numeric keypad), so the full set of keys is available.
 * Two NPN transistors invert the levels - see README.md for the circuit.
 *
 * Board: Arduino Pro Micro / Leonardo (ATmega32U4):
 *   PS/2 CLK  -> pin 3 (INT0)        PS/2 DATA -> pin 4
 *   Q601A RxD (data FROM the keyboard) <- pin 1 (TX1)
 *   Q601A TxD (data TO the keyboard)   -> pin 0 (RX1)
 *   USB (virtual COM port, any speed): TYPING FROM A TERMINAL - every character
 *   typed or pasted, for example in PuTTY, goes to the Q601A as a key press.
 *   Ctrl+] opens one line for configuration commands (type ? and Enter).
 *
 * STOP on the Q601A (code 73h): alone = pause, with Shift/Ctrl = BREAK (INT 1Bh, BIOS F107:1E50).
 * Ctrl+C (PS/2 and terminal) and Ctrl+Pause send Ctrl+STOP, which is BREAK.
 * Arduino Nano/Uno: the Q601A is on Serial (pins 0/1), PS/2 CLK on pin 2, DATA on pin 4;
 *   no USB console (disconnect the Q601A while uploading).
 */

#include <EEPROM.h>

// ------------------------------------------------------------------ configuration
#if defined(__AVR_ATmega32U4__)
  #define QX        Serial1
  #define CONSOLE   Serial
  #define HAS_CONSOLE 1
  #define PS2_CLK   3
  #define PS2_DATA  4
  #define QX_RX_PIN 0
#else
  #define BOARD_NANO
  #define QX        Serial
  #define HAS_CONSOLE 0
  #define PS2_CLK   2
  #define PS2_DATA  4
  #define QX_RX_PIN 0
#endif

#define DEFAULT_BAUD   1200UL   // measured
#define QX_FORMAT      SERIAL_8E1   // measured: EVEN parity
#define US_REMAP       1        // 1 = [ ] { } < > as on a US keyboard

#define EE_MAGIC_ADDR  0
#define EE_BAUD_ADDR   2
#define EE_MAGIC       0x5132   // "Q2" (old autobaud entries are ignored)

// ------------------------------------------------------------------ Q601A codes
// Special values in the table: 0x00 = no key.
// Flags from 0x100 up add or remove Shift or Ctrl (the adapter sends them itself).
#define SH 0x100   // send with Shift pressed
#define NS 0x200   // send without Shift (even if it is held)
#define CT 0x400   // send with Ctrl

#define QX_RSHIFT_DN 0x85
#define QX_RSHIFT_UP 0x84
#define QX_LSHIFT_DN 0x87
#define QX_LSHIFT_UP 0x86
#define QX_ALT_DN    0x89
#define QX_ALT_UP    0x88
#define QX_CTRL_DN   0x8B
#define QX_CTRL_UP   0x8A
#define QX_ALT2_DN   0x8D
#define QX_ALT2_UP   0x8C
#define QX_CTRL2_DN  0x8F
#define QX_CTRL2_UP  0x8E

// PS/2 set 2, codes without the E0 prefix -> raw Q601A code
// (Q601A codes read from the BIOS tables F107:4BAE + F107:4CCE/4FCE)
static const uint16_t map_normal[0x90] PROGMEM = {
  /* 00 */ 0,
  /* 01 F9                   */ 0x0B,
  /* 02 */ 0,
  /* 03 F5                   */ 0x07,
  /* 04 F3                   */ 0x05,
  /* 05 F1                   */ 0x03,
  /* 06 F2                   */ 0x04,
  /* 07 F12                  */ 0x0F,
  /* 08 */ 0,
  /* 09 F10                  */ 0x0C,
  /* 0A F8                   */ 0x0A,
  /* 0B F6                   */ 0x09,
  /* 0C F4                   */ 0x06,
  /* 0D TAB                  */ 0x77,
  /* 0E `                    */ 0x75,
  /* 0F */ 0,
  /* 10 */ 0,
  /* 11 */ 0,
  /* 12 */ 0,
  /* 13 */ 0,
  /* 14 */ 0,
  /* 15 Q                    */ 0x51,
  /* 16 1                    */ 0x76,
  /* 17 */ 0,
  /* 18 */ 0,
  /* 19 */ 0,
  /* 1A Z                    */ 0x33,
  /* 1B S                    */ 0x44,
  /* 1C A                    */ 0x43,
  /* 1D W                    */ 0x52,
  /* 1E 2                    */ 0x61,
  /* 1F */ 0,
  /* 20 */ 0,
  /* 21 C                    */ 0x35,
  /* 22 X                    */ 0x34,
  /* 23 D                    */ 0x45,
  /* 24 E                    */ 0x53,
  /* 25 4                    */ 0x63,
  /* 26 3                    */ 0x62,
  /* 27 */ 0,
  /* 28 */ 0,
  /* 29 SPC                  */ 0x32,
  /* 2A V                    */ 0x36,
  /* 2B F                    */ 0x46,
  /* 2C T                    */ 0x55,
  /* 2D R                    */ 0x54,
  /* 2E 5                    */ 0x64,
  /* 2F */ 0,
  /* 30 */ 0,
  /* 31 N                    */ 0x38,
  /* 32 B                    */ 0x37,
  /* 33 H                    */ 0x48,
  /* 34 G                    */ 0x47,
  /* 35 Y                    */ 0x56,
  /* 36 6                    */ 0x65,
  /* 37 */ 0,
  /* 38 */ 0,
  /* 39 */ 0,
  /* 3A M                    */ 0x39,
  /* 3B J                    */ 0x49,
  /* 3C U                    */ 0x57,
  /* 3D 7                    */ 0x66,
  /* 3E 8                    */ 0x67,
  /* 3F */ 0,
  /* 40 */ 0,
  /* 41 ,                    */ 0x3A,
  /* 42 K                    */ 0x4A,
  /* 43 I                    */ 0x58,
  /* 44 O                    */ 0x59,
  /* 45 0                    */ 0x69,
  /* 46 9                    */ 0x68,
  /* 47 */ 0,
  /* 48 */ 0,
  /* 49 .                    */ 0x3B,
  /* 4A /                    */ 0x4F,
  /* 4B L                    */ 0x4B,
  /* 4C ;                    */ 0x4C,
  /* 4D P                    */ 0x5A,
  /* 4E -                    */ 0x6A,
  /* 4F */ 0,
  /* 50 */ 0,
  /* 51 */ 0,
  /* 52 '                    */ 0x4D,
  /* 53 */ 0,
  /* 54 [                    */ 0x5C|SH,
  /* 55 =                    */ 0x6B,
  /* 56 */ 0,
  /* 57 */ 0,
  /* 58 CAPS                 */ 0x42,
  /* 59 */ 0,
  /* 5A ENTER                */ 0x4E,
  /* 5B ]                    */ 0x5D|SH,
  /* 5C */ 0,
  /* 5D \\                   */ 0x6C,
  /* 5E */ 0,
  /* 5F */ 0,
  /* 60 */ 0,
  /* 61 */ 0,
  /* 62 */ 0,
  /* 63 */ 0,
  /* 64 */ 0,
  /* 65 */ 0,
  /* 66 BS                   */ 0x6D,
  /* 67 */ 0,
  /* 68 */ 0,
  /* 69 KP1                  */ 0x27,
  /* 6A */ 0,
  /* 6B KP4                  */ 0x1B,
  /* 6C KP7                  */ 0x2B,
  /* 6D */ 0,
  /* 6E */ 0,
  /* 6F */ 0,
  /* 70 KP0                  */ 0x17,
  /* 71 KP.                  */ 0x16,
  /* 72 KP2                  */ 0x26,
  /* 73 KP5                  */ 0x1A,
  /* 74 KP6                  */ 0x19,
  /* 75 KP8                  */ 0x2A,
  /* 76 ESC                  */ 0x74,
  /* 77 */ 0,
  /* 78 F11                  */ 0x0E,
  /* 79 KP+                  */ 0x28,
  /* 7A KP3                  */ 0x25,
  /* 7B KP-                  */ 0x2C,
  /* 7C KP*                  */ 0x2D,
  /* 7D KP9                  */ 0x29,
  /* 7E ScrollLock=Ctrl+BS   */ 0x6D|CT,
  /* 7F */ 0,
  /* 80 */ 0,
  /* 81 */ 0,
  /* 82 */ 0,
  /* 83 F7                   */ 0x08,
  /* 84 */ 0,
  /* 85 */ 0,
  /* 86 */ 0,
  /* 87 */ 0,
  /* 88 */ 0,
  /* 89 */ 0,
  /* 8A */ 0,
  /* 8B */ 0,
  /* 8C */ 0,
  /* 8D */ 0,
  /* 8E */ 0,
  /* 8F */ 0,
};
// Notes:
//  F1..F10 -> 03,04,05,06,07,09,08,0A,0B,0C (F6 and F7 are swapped on the Q601A)
//  F11, F12 -> 0E, 0F ("PF11/PF12" keys, the BIOS returns the codes of Shift+F1/F2)
//  PS/2 code of F6 = 0x0B -> 09 ; F7 = 0x83 -> 08

// codes with the E0 prefix
struct E0Map { uint8_t ps2; uint16_t qx; };
static const E0Map map_e0[] PROGMEM = {
  {0x75, 0x3C},        // Up
  {0x6B, 0x3D},        // Left
  {0x74, 0x3E},        // Right
  {0x72, 0x3F},        // Down
  {0x70, 0x5E},        // Insert
  {0x71, 0x6E},        // Delete
  {0x6C, 0x3D | SH},   // Home  = Shift+Left  (BIOS: code 47h)
  {0x69, 0x3E | SH},   // End   = Shift+Right (4Fh)
  {0x7D, 0x3C | SH},   // PgUp  = Shift+Up    (49h)
  {0x7A, 0x3F | SH},   // PgDn  = Shift+Down  (51h)
  {0x4A, 0x2E},        // KP /
  {0x5A, 0x15},        // KP Enter
  {0x7C, 0x6E | CT},   // PrintScreen = Ctrl+DEL (BIOS: INT 5)
  {0x7E, 0x73},        // Ctrl+Pause (Break) -> Ctrl+STOP = BREAK
  {0x1F, 0x73},        // left Win  -> STOP/BREAK
  {0x27, 0x5F},        // right Win -> CB key (code A0h)
  {0x2F, 0x6F},        // Menu      -> CC key (code A1h)
};

// ASCII -> Q601A key for typing from a USB terminal (made from BIOS tables F107:4BAE and F107:4CCE, country 0)
// SH = with Shift, CT = with Ctrl, NS = without Shift; 0 = none
static const uint16_t ascii_map[128] PROGMEM = {
  0, 0x43|CT, 0x37|CT, 0x73|CT, 0x45|CT, 0x53|CT, 0x46|CT, 0x47|CT,   // 00
  0x6D|NS, 0x77|NS, 0x49|CT, 0x4A|CT, 0x4B|CT, 0x4E|NS, 0x38|CT, 0x59|CT,   // 08
  0x5A|CT, 0x51|CT, 0x54|CT, 0x44|CT, 0x55|CT, 0x57|CT, 0x36|CT, 0x52|CT,   // 10
  0x34|CT, 0x56|CT, 0x33|CT, 0x74|NS, 0x6C|CT, 0x5D|CT, 0x65|CT, 0x6A|CT,   // 18
  0x32|NS, 0x76|SH, 0x4D|SH, 0x62|SH, 0x63|SH, 0x64|SH, 0x66|SH, 0x4D|NS,   // 20
  0x68|SH, 0x69|SH, 0x67|SH, 0x6B|SH, 0x3A|NS, 0x6A|NS, 0x3B|NS, 0x4F|NS,   // 28
  0x69|NS, 0x76|NS, 0x61|NS, 0x62|NS, 0x63|NS, 0x64|NS, 0x65|NS, 0x66|NS,   // 30
  0x67|NS, 0x68|NS, 0x4C|SH, 0x4C|NS, 0x5C|NS, 0x6B|NS, 0x5D|NS, 0x4F|SH,   // 38
  0x61|SH, 0x43|SH, 0x37|SH, 0x35|SH, 0x45|SH, 0x53|SH, 0x46|SH, 0x47|SH,   // 40
  0x48|SH, 0x58|SH, 0x49|SH, 0x4A|SH, 0x4B|SH, 0x39|SH, 0x38|SH, 0x59|SH,   // 48
  0x5A|SH, 0x51|SH, 0x54|SH, 0x44|SH, 0x55|SH, 0x57|SH, 0x36|SH, 0x52|SH,   // 50
  0x34|SH, 0x56|SH, 0x33|SH, 0x5C|SH, 0x6C|NS, 0x5D|SH, 0x65|SH, 0x6A|SH,   // 58
  0x75|NS, 0x43|NS, 0x37|NS, 0x35|NS, 0x45|NS, 0x53|NS, 0x46|NS, 0x47|NS,   // 60
  0x48|NS, 0x58|NS, 0x49|NS, 0x4A|NS, 0x4B|NS, 0x39|NS, 0x38|NS, 0x59|NS,   // 68
  0x5A|NS, 0x51|NS, 0x54|NS, 0x44|NS, 0x55|NS, 0x57|NS, 0x36|NS, 0x52|NS,   // 70
  0x34|NS, 0x56|NS, 0x33|NS, 0x5B|NS, 0x6C|SH, 0x5B|SH, 0x75|SH, 0x6D|NS,   // 78
};
// (0x7F = Backspace in PuTTY -> BS; 0x0A is handled separately;
//  0x03 Ctrl+C -> Ctrl+STOP = BREAK, interrupts GW-BASIC and DOS)

// ------------------------------------------------------------------ PS/2 receiving
volatile uint8_t  ps2_buf[32];
volatile uint8_t  ps2_head = 0, ps2_tail = 0;
volatile uint16_t ps2_shift = 0;
volatile uint8_t  ps2_bits = 0;
volatile uint32_t ps2_last_us = 0;
volatile bool     ps2_tx_mode = false;

void ps2_isr() {
  if (ps2_tx_mode) return;
  uint32_t now = micros();
  if (now - ps2_last_us > 2000) { ps2_bits = 0; ps2_shift = 0; }  // resync
  ps2_last_us = now;
  uint8_t bit = digitalRead(PS2_DATA);
  ps2_shift |= (uint16_t)bit << ps2_bits;
  if (++ps2_bits == 11) {
    uint8_t data = (ps2_shift >> 1) & 0xFF;
    if ((ps2_shift & 1) == 0 && (ps2_shift & 0x400)) {
      uint8_t n = (ps2_head + 1) & 31;
      if (n != ps2_tail) { ps2_buf[ps2_head] = data; ps2_head = n; }
    }
    ps2_bits = 0; ps2_shift = 0;
  }
}

int ps2_read() {
  if (ps2_head == ps2_tail) return -1;
  uint8_t c = ps2_buf[ps2_tail];
  ps2_tail = (ps2_tail + 1) & 31;
  return c;
}

static bool wait_clk(uint8_t level, uint16_t timeout_us) {
  uint32_t t0 = micros();
  while (digitalRead(PS2_CLK) != level)
    if (micros() - t0 > timeout_us) return false;
  return true;
}

// sends a byte to the PS/2 keyboard (e.g. to set the lamps)
bool ps2_write(uint8_t b) {
  ps2_tx_mode = true;
  pinMode(PS2_CLK, OUTPUT);  digitalWrite(PS2_CLK, LOW);
  delayMicroseconds(120);
  pinMode(PS2_DATA, OUTPUT); digitalWrite(PS2_DATA, LOW);
  pinMode(PS2_CLK, INPUT_PULLUP);
  uint8_t parity = 1;
  bool ok = true;
  for (uint8_t i = 0; i < 10 && ok; i++) {
    ok = wait_clk(LOW, 15000);
    uint8_t v;
    if (i < 8) { v = (b >> i) & 1; parity ^= v; }
    else if (i == 8) v = parity;
    else v = 1;   // stop
    if (v) pinMode(PS2_DATA, INPUT_PULLUP); else { pinMode(PS2_DATA, OUTPUT); digitalWrite(PS2_DATA, LOW); }
    if (ok) ok = wait_clk(HIGH, 2000);
  }
  pinMode(PS2_DATA, INPUT_PULLUP);
  if (ok) ok = wait_clk(LOW, 2000);   // ACK
  if (ok) ok = wait_clk(HIGH, 2000);
  ps2_bits = 0; ps2_shift = 0;
  ps2_tx_mode = false;
  // read FA (ACK) from the keyboard
  uint32_t t0 = millis();
  while (millis() - t0 < 30) {
    int c = ps2_read();
    if (c == 0xFA) return ok;
    if (c >= 0) break;
  }
  return ok;
}

// ------------------------------------------------------------------ state
unsigned long qx_baud = DEFAULT_BAUD;
bool  hold = false;               // C0h = stop sending
uint8_t outq[64];
uint8_t oq_head = 0, oq_tail = 0;
bool  lshift = false, rshift = false, ctrl = false, alt = false;
uint8_t leds = 2, leds_sent = 0xFF;   // bit0 scroll, bit1 num, bit2 caps
bool  numlock = true;               // Num Lock of the adapter (the Q601A does not have it)
bool  console_monitor = false;

void qx_put(uint8_t c) {
  uint8_t n = (oq_head + 1) & 63;
  if (n != oq_tail) { outq[oq_head] = c; oq_head = n; }
}

void qx_flush_queue() {
  while (!hold && oq_tail != oq_head) {
    uint8_t c = outq[oq_tail];
    oq_tail = (oq_tail + 1) & 63;
    QX.write(c);
#if HAS_CONSOLE
    if (console_monitor) { CONSOLE.print(F("-> Q601A ")); CONSOLE.println(c, HEX); }
#endif
  }
}

// sends a key, adding or removing Shift if needed
void send_key(uint16_t code) {
  uint8_t raw = code & 0xFF;
  bool anyshift = lshift || rshift;
  if (code & CT) qx_put(QX_CTRL_DN);
  if ((code & SH) && !anyshift) qx_put(QX_LSHIFT_DN);
  if ((code & NS) && anyshift) {
    if (lshift) qx_put(QX_LSHIFT_UP);
    if (rshift) qx_put(QX_RSHIFT_UP);
  }
  qx_put(raw);
  if ((code & NS) && anyshift) {
    if (lshift) qx_put(QX_LSHIFT_DN);
    if (rshift) qx_put(QX_RSHIFT_DN);
  }
  if ((code & SH) && !anyshift) qx_put(QX_LSHIFT_UP);
  if (code & CT) qx_put(QX_CTRL_UP);
}

// characters that are in other places on the Q601A than on a US keyboard
uint16_t us_remap(uint8_t ps2, uint16_t code) {
#if US_REMAP
  bool s = lshift || rshift;
  switch (ps2) {
    case 0x54: return s ? (0x5B | NS) : (0x5C | SH);   // [ {   ({ } are on key 5B)
    case 0x5B: return s ? (0x5B | SH) : (0x5D | SH);   // ] }
    case 0x41: return s ? (0x5C | NS) : 0x3A;          // , <
    case 0x49: return s ? (0x5D | NS) : 0x3B;          // . >
  }
#endif
  return code;
}

// ------------------------------------------------------------------ PS/2 -> Q601A
bool e0 = false, brk = false;
uint8_t e1_skip = 0;

void handle_ps2(uint8_t c) {
#if HAS_CONSOLE
  if (console_monitor) { CONSOLE.print(F("PS2 ")); CONSOLE.println(c, HEX); }
#endif
  if (e1_skip) { e1_skip--; if (e1_skip == 0) send_key(0x73); return; }  // Pause -> STOP
  if (c == 0xE1) { e1_skip = 7; return; }
  if (c == 0xE0) { e0 = true; return; }
  if (c == 0xF0) { brk = true; return; }
  if (c == 0xAA || c == 0xFA || c == 0xFE || c == 0xEE) { e0 = brk = false; return; }

  bool is_e0 = e0, is_break = brk;
  e0 = brk = false;

  // modifiers: send press and release
  if (!is_e0 && c == 0x12) { if (lshift != !is_break) { lshift = !is_break; qx_put(lshift ? QX_LSHIFT_DN : QX_LSHIFT_UP); } return; }
  if (!is_e0 && c == 0x59) { if (rshift != !is_break) { rshift = !is_break; qx_put(rshift ? QX_RSHIFT_DN : QX_RSHIFT_UP); } return; }
  if (c == 0x14) { ctrl = !is_break; qx_put(is_e0 ? (ctrl ? QX_CTRL2_DN : QX_CTRL2_UP) : (ctrl ? QX_CTRL_DN : QX_CTRL_UP)); return; }
  if (c == 0x11) { alt = !is_break;  qx_put(is_e0 ? (alt ? QX_ALT2_DN : QX_ALT2_UP) : (alt ? QX_ALT_DN : QX_ALT_UP)); return; }
  if (is_e0 && c == 0x12) return;      // fake Shift sent with PrintScreen
  if (is_break) return;                // the Q601A does not get releases of ordinary keys

  uint16_t code = 0;
  if (is_e0) {
    for (uint8_t i = 0; i < sizeof(map_e0) / sizeof(map_e0[0]); i++) {
      if (pgm_read_byte(&map_e0[i].ps2) == c) { code = pgm_read_word(&map_e0[i].qx); break; }
    }
  } else if (c < 0x90) {
    code = pgm_read_word(&map_normal[c]);
    code = us_remap(c, code);
    if (c == 0x77) {                        // Num Lock is handled by the adapter
      numlock = !numlock;
      if (numlock) leds |= 2; else leds &= ~2;
      return;
    }
    if (!numlock) {
      // Num Lock off: numeric keypad as on a PC (arrows, Home, End...)
      switch (c) {
        case 0x75: code = 0x3C; break;        // KP8 -> up
        case 0x72: code = 0x3F; break;        // KP2 -> down
        case 0x6B: code = 0x3D; break;        // KP4 -> left
        case 0x74: code = 0x3E; break;        // KP6 -> right
        case 0x6C: code = 0x3D | SH; break;   // KP7 -> Home
        case 0x69: code = 0x3E | SH; break;   // KP1 -> End
        case 0x7D: code = 0x3C | SH; break;   // KP9 -> PgUp
        case 0x7A: code = 0x3F | SH; break;   // KP3 -> PgDn
        case 0x70: code = 0x5E; break;        // KP0 -> INS
        case 0x71: code = 0x6E; break;        // KP. -> DEL
        case 0x73: return;                    // KP5 -> nothing
      }
    }
  }
  // Ctrl+C -> Ctrl+STOP: BREAK (GW-BASIC reacts only to STOP, not to ^C)
  if (ctrl && !is_e0 && c == 0x21) code = 0x73;
  if (code) send_key(code);
}

// ------------------------------------------------------------------ Q601A -> adapter
void handle_qx(uint8_t c) {
#if HAS_CONSOLE
  if (console_monitor) { CONSOLE.print(F("Q601A-> ")); CONSOLE.println(c, HEX); }
#endif
  switch (c) {
    case 0xE0:   // query during the self-test: FF, modifier state, 00
      QX.write(0xFF);
      if (lshift) QX.write(QX_LSHIFT_DN);
      if (rshift) QX.write(QX_RSHIFT_DN);
      QX.write(0x00);
      break;
    case 0x80:   // initialisation
      QX.write(0x00);
      break;
    case 0xC0: hold = true;  break;
    case 0xC1: hold = false; break;
    case 0x40: leds &= ~4; break;    // CAPS off
    case 0x41: leds |= 4;  break;    // CAPS on
    case 0x42: break;                // Q601A numeric mode - the Num Lock lamp
    case 0x43: break;                // belongs to the adapter, so ignore it
    case 0x46: leds &= ~1; break;    // KANA -> Scroll Lock LED
    case 0x47: leds |= 1;  break;
    default: break;
  }
}

// ------------------------------------------------------------------ speed
static const unsigned long std_rates[] = {300, 600, 1200, 2400, 4800, 9600, 19200, 38400};

unsigned long snap_rate(float bit_us) {
  float best = 1e9; unsigned long r = 0;
  for (uint8_t i = 0; i < sizeof(std_rates) / sizeof(std_rates[0]); i++) {
    float t = 1e6 / std_rates[i];
    float e = fabs(t - bit_us) / t;
    if (e < best) { best = e; r = std_rates[i]; }
  }
  return best < 0.15 ? r : 0;
}

// Measured on the line from the Q601A: the first byte after RESET is E0h ->
// start bit + 5 zeros = 6 bits low.
unsigned long autobaud(uint32_t wait_ms) {
  QX.end();
  pinMode(QX_RX_PIN, INPUT_PULLUP);
  uint32_t t0 = millis();
  unsigned long res = 0;
  while (millis() - t0 < wait_ms) {
    unsigned long w = pulseIn(QX_RX_PIN, LOW, 500000UL);
    if (w == 0) continue;
#if HAS_CONSOLE
    CONSOLE.print(F("low pulse: ")); CONSOLE.print(w); CONSOLE.println(F(" us"));
#endif
    // E0h -> 6 bits, 80h -> 8, C0h -> 7
    res = snap_rate(w / 6.0);
    if (res) break;
  }
  QX.begin(res ? res : qx_baud, QX_FORMAT);
  return res;
}

void save_baud(unsigned long b) {
  EEPROM.put(EE_BAUD_ADDR, b);
  uint16_t m = EE_MAGIC; EEPROM.put(EE_MAGIC_ADDR, m);
}

// ------------------------------------------------------------------ USB console
#if HAS_CONSOLE
#define EE_TYPE_MAGIC_ADDR 10
#define EE_GAP_ADDR        6
#define EE_ENTER_ADDR      8
#define EE_TYPE_MAGIC      0x5133

uint16_t type_gap   = 25;    // ms of pause between characters
uint16_t type_enter = 300;   // ms of pause after Enter (GW-BASIC/DOS processes the line)
uint16_t next_wait  = 0;
bool     cmd_mode   = false;
bool     last_cr    = false;
bool     was_idle   = true;
uint32_t idle_since = 0;
uint8_t  esc_state  = 0;     // 0 none, 1 after ESC, 2 in a sequence ESC [ / ESC O
char     esc_kind   = 0;
uint8_t  esc_num    = 0;
uint32_t esc_t      = 0;
unsigned long typed = 0;

char cbuf[24]; uint8_t clen = 0;

void save_type_cfg() {
  EEPROM.put(EE_GAP_ADDR, type_gap); EEPROM.put(EE_ENTER_ADDR, type_enter);
  uint16_t m = EE_TYPE_MAGIC; EEPROM.put(EE_TYPE_MAGIC_ADDR, m);
}

void console_cmd(char *s) {
  if (s[0] == 'b' && s[1] == ' ') {
    unsigned long b = atol(s + 2);
    if (b >= 110 && b <= 115200) { qx_baud = b; save_baud(b); QX.begin(b, QX_FORMAT); CONSOLE.print(F("baud=")); CONSOLE.println(b); }
  } else if (s[0] == 'd' && s[1] == ' ') {
    type_gap = atoi(s + 2); save_type_cfg();
    CONSOLE.print(F("pause between characters ")); CONSOLE.print(type_gap); CONSOLE.println(F(" ms"));
  } else if (s[0] == 'e' && s[1] == ' ') {
    type_enter = atoi(s + 2); save_type_cfg();
    CONSOLE.print(F("pause after Enter ")); CONSOLE.print(type_enter); CONSOLE.println(F(" ms"));
  } else if (s[0] == 'a') {
    CONSOLE.println(F("Autobaud: press RESET on the Q601A (waiting 20 s)..."));
    unsigned long r = autobaud(20000);
    if (r) { qx_baud = r; save_baud(r); CONSOLE.print(F("detected ")); CONSOLE.println(r); }
    else CONSOLE.println(F("not detected"));
  } else if (s[0] == 'm') {
    console_monitor = !console_monitor;
    CONSOLE.print(F("monitor ")); CONSOLE.println(console_monitor ? F("ON") : F("OFF"));
  } else if (s[0] == 't' && s[1] == ' ') {
    uint8_t v = strtoul(s + 2, NULL, 16); QX.write(v);
    CONSOLE.print(F("sent ")); CONSOLE.println(v, HEX);
  } else {
    CONSOLE.println(F("d <ms> pause between characters | e <ms> pause after Enter"));
    CONSOLE.println(F("t <code> raw Q601A key code, hexadecimal, not ASCII (t 32 = space, t 4E = Enter)"));
    CONSOLE.println(F("m monitor | b <baud> | a autobaud"));
    CONSOLE.print(F("d=")); CONSOLE.print(type_gap); CONSOLE.print(F(" e=")); CONSOLE.print(type_enter);
    CONSOLE.print(F(" baud=")); CONSOLE.print(qx_baud); CONSOLE.print(F(" caps=")); CONSOLE.print((leds & 4) ? 1 : 0);
    CONSOLE.print(F(" typed=")); CONSOLE.println(typed);
  }
}

// the line to the Q601A is free (queue empty, transmit buffer empty, no C0h)
bool qx_idle() {
  return !hold && oq_tail == oq_head && QX.availableForWrite() >= SERIAL_TX_BUFFER_SIZE - 1;
}

void type_key(uint16_t code, uint16_t wait) {
  send_key(code);
  next_wait = wait;
  was_idle = false;
  typed++;
}

// F1..F12 in Q601A order (as in map_normal)
static const uint8_t fkeys[12] PROGMEM = {0x03,0x04,0x05,0x06,0x07,0x09,0x08,0x0A,0x0B,0x0C,0x0E,0x0F};

// end of a sequence ESC [ ... / ESC O ... sent by PuTTY
uint16_t vt_key(char kind, uint8_t n, char fin) {
  switch (fin) {
    case 'A': return 0x3C;            // up
    case 'B': return 0x3F;            // down
    case 'C': return 0x3E;            // right
    case 'D': return 0x3D;            // left
    case 'H': return 0x3D | SH;       // Home
    case 'F': return 0x3E | SH;       // End
    case 'P': case 'Q': case 'R': case 'S':
      if (kind == 'O') return pgm_read_byte(&fkeys[fin - 'P']);   // F1..F4 (ESC O P)
      return 0;
    case '~':
      switch (n) {
        case 1: return 0x3D | SH;     // Home
        case 2: return 0x5E;          // Insert
        case 3: return 0x6E;          // Delete
        case 4: return 0x3E | SH;     // End
        case 5: return 0x3C | SH;     // PgUp
        case 6: return 0x3F | SH;     // PgDn
      }
      if (n >= 11 && n <= 15) return pgm_read_byte(&fkeys[n - 11]);   // F1..F5
      if (n >= 17 && n <= 21) return pgm_read_byte(&fkeys[n - 12]);   // F6..F10
      if (n == 23 || n == 24) return pgm_read_byte(&fkeys[n - 13]);   // F11, F12
      return 0;
  }
  return 0;
}

// one byte from the terminal in typing mode; returns true if a key was sent
bool type_byte(uint8_t ch) {
  if (esc_state == 1) {
    if (ch == '[' || ch == 'O') { esc_state = 2; esc_kind = ch; esc_num = 0; return false; }
    esc_state = 0;
    type_key(0x74, type_gap);           // ESC alone; go on with the current character
  } else if (esc_state == 2) {
    if (ch >= '0' && ch <= '9') { esc_num = esc_num * 10 + (ch - '0'); return false; }
    if (ch == ';') return false;        // modifiers (e.g. 1;5A) - ignored
    esc_state = 0;
    uint16_t k = vt_key(esc_kind, esc_num, ch);
    if (k) { type_key(k, type_gap); return true; }
    return false;
  }

  if (ch == 0x1B) { esc_state = 1; esc_t = millis(); return false; }
  if (ch == 0x1D) {                     // Ctrl+] -> command line
    cmd_mode = true; clen = 0;
    CONSOLE.print(F("\r\nqx> "));
    return false;
  }
  if (ch == '\n' && last_cr) { last_cr = false; return false; }   // CR LF = one Enter
  last_cr = (ch == '\r');
  if (ch == '\r' || ch == '\n') { type_key(0x4E | NS, type_enter); return true; }
  if (ch >= 0x80) return false;         // skip characters outside ASCII

  uint16_t code = pgm_read_word(&ascii_map[ch]);
  if (!code) return false;
  if ((leds & 4) && ((ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z'))) {
    // CAPS LOCK on the Q601A swaps the letter case - compensate for it
    if (code & SH) code = (code & ~SH) | NS; else if (code & NS) code = (code & ~NS) | SH;
  }
  type_key(code, type_gap);
  return true;
}

void console_poll() {
  if (cmd_mode) {
    while (CONSOLE.available()) {
      char ch = CONSOLE.read();
      if (ch == '\r' || ch == '\n') {
        cbuf[clen] = 0; CONSOLE.println();
        if (clen) console_cmd(cbuf);
        clen = 0; cmd_mode = false; last_cr = (ch == '\r');
        CONSOLE.println(F("[typing to the Q601A]"));
        return;
      }
      if (ch == 0x1D && clen == 0) { cmd_mode = false; CONSOLE.println(); type_key(0x5D | CT, type_gap); return; }  // Ctrl+] Ctrl+]
      if ((ch == 0x08 || ch == 0x7F) && clen) { clen--; CONSOLE.print(F("\b \b")); continue; }
      if (ch >= 0x20 && clen < sizeof(cbuf) - 1) { cbuf[clen++] = ch; CONSOLE.write(ch); }
    }
    return;
  }

  bool idle = qx_idle();
  if (idle && !was_idle) idle_since = millis();
  was_idle = idle;
  if (!idle || millis() - idle_since < next_wait) return;

  // ESC alone (nothing more within 50 ms) -> ESC key
  if (esc_state && !CONSOLE.available() && millis() - esc_t > 50) {
    esc_state = 0; type_key(0x74, type_gap); return;
  }
  // read from USB only when sending is possible - the PC then holds back
  // by itself (USB NAK), so nothing is lost when pasting long texts
  while (CONSOLE.available()) {
    if (type_byte(CONSOLE.read())) return;
    if (cmd_mode) return;
  }
}
#endif

// ------------------------------------------------------------------ setup/loop
void setup() {
  uint16_t m; EEPROM.get(EE_MAGIC_ADDR, m);
  bool have = (m == EE_MAGIC);
  if (have) EEPROM.get(EE_BAUD_ADDR, qx_baud);
  if (qx_baud < 110 || qx_baud > 115200) { qx_baud = DEFAULT_BAUD; have = false; }

  pinMode(PS2_CLK, INPUT_PULLUP);
  pinMode(PS2_DATA, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PS2_CLK), ps2_isr, FALLING);

#if HAS_CONSOLE
  CONSOLE.begin(115200);
  EEPROM.get(EE_TYPE_MAGIC_ADDR, m);
  if (m == EE_TYPE_MAGIC) {
    EEPROM.get(EE_GAP_ADDR, type_gap); EEPROM.get(EE_ENTER_ADDR, type_enter);
    if (type_gap > 2000) type_gap = 25;
    if (type_enter > 5000) type_enter = 300;
  }
#endif
  QX.begin(qx_baud, QX_FORMAT);

  // In case we missed E0h - the BIOS waits for 00h forever.
  QX.write(0x00);
}

void loop() {
  static bool typematic_set = false;
  if (!typematic_set && millis() > 1500) {
    // auto-repeat as on the original: 500 ms delay, 20 characters/s
    if (ps2_write(0xF3)) ps2_write(0x24);
    typematic_set = true;
  }
  int c;
  while ((c = ps2_read()) >= 0) handle_ps2(c);
  while (QX.available()) handle_qx(QX.read());
  qx_flush_queue();

  if (leds != leds_sent) {
    if (ps2_write(0xED)) ps2_write(leds);
    leds_sent = leds;
  }
#if HAS_CONSOLE
  console_poll();
#endif
}
