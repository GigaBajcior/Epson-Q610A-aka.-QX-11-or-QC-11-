# CamelForth for the Epson Q601A (QX-11)

A ready-to-use floppy disk with CamelForth, a small and friendly Forth programming language,
for the Epson Q601A (also known as the QX-11, QC-11 and Abacus).

![CamelForth on a real Epson Q601A](images/fibo.jpg)

CamelForth was written by Bradford J. Rodriguez. The program on this disk is the original
CamelForth/86 version 1.0, without any changes.

**Source: https://www.camelforth.com/news.php**

## What you need

- An Epson Q601A (QX-11, QC-11 or Abacus)
- 512 KB of memory (this is what it was tested with)
- A 360 KB floppy disk, or a floppy drive emulator

## How to start

1. Write `CAMELFORTH_Q601A.img` to a 360 KB floppy disk, or load it into your drive emulator.
2. Put the disk in drive A: and switch the computer on.
3. CamelForth starts by itself. Type your commands and press Enter.

Type `BYE` to go back to DOS. To start again, type `CAMEL86`.

**Using an external drive (C:)?** The Q601A does not start from external drives by default.
Type `C:`, then `EXTBOOT`, and reset the computer. You only need to do this once, unless the
computer's battery is flat. `EXTBOOT /OFF` turns it off again.

## First steps

**Use capital letters.** CamelForth does not recognise commands typed in lower case, so turn Caps Lock on.

Add two numbers and print the result:

```forth
2 3 + .
```

Teach it a new word that prints a star, then use it:

```forth
: STAR 42 EMIT ;
STAR STAR STAR
```

Draw a triangle:

```forth
: STARS 0 DO STAR LOOP ;
: TRIANGLE 10 1 DO CR I STARS LOOP ;
TRIANGLE
```

Print Fibonacci numbers, as in the photo:

```forth
: FIBO 0 1 16 0 DO DUP ROT + DUP . CR LOOP ;
FIBO
```

`WORDS` lists everything CamelForth knows, including the words you have added.

## Good to know

- Your own words are gone when you leave CamelForth. It has no command for saving them.
- You can keep a program in a text file and run it from DOS with `CAMEL86 <MYPROG.TXT`.
  The last line of the file must be `BYE`.

## What is in this folder

- `CAMELFORTH_Q601A.img` – the floppy disk. Besides CamelForth it has the author's own guide
  (`README.86`), the list of all words (`GLOSSARY.86`) and the licence (`COPYING`).
  To read them on the Q601A, type for example `TYPE README.86`.
- `cam86-10.zip` – the original package from the author, with the source code.

## Licence

CamelForth for the Intel 8086, Copyright 1996 Bradford J. Rodriguez. It is free software under the
GNU General Public License, version 3 or later, and comes without any warranty. The full licence
text is in the file `COPYING`, on the disk and in the package.

Floppy disk for the Q601A (2027): GigaBajcior and Claude Opus 5.6
