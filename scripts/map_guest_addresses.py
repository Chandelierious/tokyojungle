#!/usr/bin/env python3
"""Carry guest addresses from one decrypted Tokyo Jungle ELF to another.

The port names places in the game by address: call sites, function entries,
TOC slots and the variables those slots point at. A game update moves all of
them. This tool finds where each one went, so a version port does not have to
be done by hand.

How it matches: every instruction is masked down to what survives relinking
(branch targets, r2-relative displacements and lis/addis immediates are
dropped), and a window of masked instructions around the old address is looked
up in the new ELF. Only windows that occur exactly once in the new ELF count.

    --code ADDR       a code address (function entry or return address)
    --toc-disp DISP   a displacement from r2, as in vm_read32(toc + 0x1328)
    --data ADDR       a variable the code reaches through a TOC slot

An address with no unique match is reported as such and makes the exit code 1;
check those by hand. Developer tool: it reads two ELFs and prints, nothing else.

Example (v1.00 -> v1.01):
    python scripts/map_guest_addresses.py 100/EBOOT.ELF 101/EBOOT.ELF \
        --code 0x1F0EBC --toc-disp 0x1328 --data 0xC0410C
"""
import argparse
import struct
import sys
from collections import Counter, defaultdict

WINDOW = 12
R2_RELATIVE_OPCODES = set(range(32, 56)) | {14, 15, 58, 62}


class Elf:
    def __init__(self, path):
        self.data = open(path, 'rb').read()
        if self.data[:6] != b'\x7fELF\x02\x02':
            raise ValueError(f'{path}: not a 64-bit big-endian ELF')
        phoff = struct.unpack_from('>Q', self.data, 0x20)[0]
        phnum = struct.unpack_from('>H', self.data, 0x38)[0]
        self.segments = []
        for i in range(phnum):
            kind, _, offset, address, _, file_size = struct.unpack_from('>IIQQQQ', self.data, phoff + i*56)
            if kind == 1 and file_size:
                self.segments.append((address, offset, file_size))
        if len(self.segments) < 2:
            raise ValueError(f'{path}: expected a code and a data segment')
        self.code_base, offset, size = self.segments[0]
        self.code = list(struct.unpack_from(f'>{size//4}I', self.data, offset))
        self.masked = [mask(word) for word in self.code]
        # The entry point is a descriptor: code address, then the TOC.
        entry = struct.unpack_from('>Q', self.data, 0x18)[0]
        self.toc = self.read32(entry + 4)

    def read32(self, address):
        for base, offset, size in self.segments:
            if base <= address < base + size - 3:
                return struct.unpack_from('>I', self.data, offset + address - base)[0]
        return None

    def data_words(self, value):
        """Addresses of aligned data words equal to value."""
        base, offset, size = self.segments[1]
        blob, pattern = self.data[offset:offset+size], struct.pack('>I', value)
        found, at = [], blob.find(pattern)
        while at >= 0:
            if at % 4 == 0:
                found.append(base + at)
            at = blob.find(pattern, at + 1)
        return found

    def toc_sites(self, displacement):
        """Code addresses of loads from r2 + displacement."""
        return [self.code_base + i*4 for i, word in enumerate(self.code)
                if r2_displacement(word) == displacement]


def mask(word):
    opcode = word >> 26
    if opcode == 18:
        return word & 0xFC000003
    if opcode == 16:
        return word & 0xFFFF0003
    if opcode == 15 or (opcode in R2_RELATIVE_OPCODES and (word >> 16) & 31 == 2):
        return word & 0xFFFF0000
    return word


def r2_displacement(word):
    """Displacement of a load from r2 (lwz or ld), else None."""
    opcode = word >> 26
    if opcode not in (32, 58) or (word >> 16) & 31 != 2:
        return None
    value = word & (0xFFFC if opcode == 58 else 0xFFFF)
    return value - 0x10000 if value & 0x8000 else value


class Mapper:
    def __init__(self, old, new):
        self.old, self.new = old, new
        self.index = defaultdict(list)
        for i in range(len(new.masked) - WINDOW):
            self.index[tuple(new.masked[i:i+WINDOW])].append(i)

    def code(self, address):
        """New addresses for an old code address, by number of agreeing windows."""
        at = (address - self.old.code_base) // 4
        votes = Counter()
        for back in range(WINDOW):
            start = at - back
            if start < 0 or start + WINDOW > len(self.old.masked):
                continue
            hits = self.index.get(tuple(self.old.masked[start:start+WINDOW]), ())
            if len(hits) == 1:
                votes[self.new.code_base + (hits[0] + back)*4] += 1
        return votes

    def toc_displacement(self, displacement):
        """New r2 displacements for an old one, by number of agreeing call sites."""
        votes = Counter()
        for site in self.old.toc_sites(displacement):
            for candidate in self.code(site):
                moved = r2_displacement(self.new.code[(candidate - self.new.code_base)//4])
                if moved is not None:
                    votes[moved] += 1
        return votes

    def data(self, address):
        """New addresses for a variable, through every TOC slot that points at it."""
        votes = Counter()
        for slot in self.old.data_words(address):
            displacement = slot - self.old.toc
            if not -0x8000 <= displacement < 0x8000:
                continue
            for moved, count in self.toc_displacement(displacement).items():
                value = self.new.read32(self.new.toc + moved)
                if value is not None:
                    votes[value] += count
        return votes


def report(label, old_text, votes, render):
    if not votes:
        print(f'{label} {old_text} -> no unique match')
        return 1
    best, count = votes.most_common(1)[0]
    others = ', '.join(f'{render(value)} x{n}' for value, n in votes.most_common()[1:])
    print(f'{label} {old_text} -> {render(best)}  ({count} agreeing)' + (f'  also: {others}' if others else ''))
    return 0


def main():
    number = lambda text: int(text, 0)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('old_elf')
    parser.add_argument('new_elf')
    parser.add_argument('--code', type=number, action='append', default=[])
    parser.add_argument('--toc-disp', type=number, action='append', default=[])
    parser.add_argument('--data', type=number, action='append', default=[])
    args = parser.parse_args()
    old, new = Elf(args.old_elf), Elf(args.new_elf)
    print(f'TOC {old.toc:#010x} -> {new.toc:#010x}')
    mapper = Mapper(old, new)
    missing = 0
    for address in args.code:
        missing += report('code', f'{address:#010x}', mapper.code(address), lambda v: f'{v:#010x}')
    for displacement in args.toc_disp:
        missing += report('toc ', f'{displacement:#x}', mapper.toc_displacement(displacement), hex)
    for address in args.data:
        missing += report('data', f'{address:#010x}', mapper.data(address), lambda v: f'{v:#010x}')
    return 1 if missing else 0


if __name__ == '__main__':
    sys.exit(main())
