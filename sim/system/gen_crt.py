#!/usr/bin/env python3
"""Cartridge images for `make carts`: one .crt per mapping, as work/crt/<name>.hex (a byte per line).

Each cartridge checks its own ROM contents from C64 code, then writes $AA $55 to $02A7/$02A8;
a mismatch writes $EE and the failing bank."""
import os

here = os.path.dirname(os.path.abspath(__file__))
out = os.path.join(here, 'work/crt')
SIG = 0x02A7
RAMCODE = 0x0340


def lo_hi(a):
    return [a & 255, a >> 8]


def lda_sta(v, a):
    return [0xA9, v, 0x8D] + lo_hi(a)


def ok(at):
    c = lda_sta(0xAA, SIG) + lda_sta(0x55, SIG + 1)
    return c + [0x4C] + lo_hi(at + len(c))


def fail(at):
    c = lda_sta(0xEE, SIG) + [0x8E] + lo_hi(SIG + 1)
    return c + [0x4C] + lo_hi(at + len(c))


def marker(bank, high=False):
    return bank ^ (0xA5 if high else 0x5A)


def bank_check(at, nbanks, high, pre=()):
    """RAM routine: select every bank through $DE00 and compare the last byte of ROML (and ROMH)."""
    head = list(pre) + [0xA2, 0x00]                               # LDX #0
    tests = [(0x9FFF, 0x5A)] + ([(0xBFFF, 0xA5)] if high else [])
    body = [0x8E, 0x00, 0xDE]                                     # STX $DE00
    size = 3 + 8 * len(tests) + 1 + 2 + 2                         # to the end of BNE loop
    end = len(head) + size
    okc = ok(at + end)
    failat = end + len(okc)
    for a, x in tests:
        body += [0x8A, 0x49, x, 0xCD] + lo_hi(a)                  # TXA, EOR #x, CMP a
        body += [0xD0, failat - (len(head) + len(body) + 2)]      # BNE fail
    body += [0xE8, 0xE0, nbanks]                                  # INX, CPX #n
    body += [0xD0, (len(head) - (len(head) + len(body) + 2)) & 255]
    assert len(body) == size
    return head + body + okc + fail(at + failat)


def copy_run(at, code):
    """Copy `code` (placed right after this stub) to RAM and jump to it."""
    stub_len = 18
    src = at + stub_len
    s = [0x78, 0xA2, 0xFF, 0x9A, 0xE8]                            # SEI, LDX #$FF, TXS, INX
    s += [0xBD] + lo_hi(src) + [0x9D] + lo_hi(RAMCODE)            # LDA src,X  STA ram,X
    s += [0xE8, 0xE0, len(code), 0xD0, (-11) & 255]               # INX, CPX #n, BNE
    s = s + [0x4C] + lo_hi(RAMCODE)
    pad = stub_len + 1 - len(s)
    assert pad == 0, len(s)
    s[6:8] = lo_hi(at + len(s))
    return s + code


def rom(size=0x2000):
    return bytearray([0xFF] * size)


def cbm80(r, code):
    r[0:9] = bytes([0x09, 0x80, 0x09, 0x80, 0xC3, 0xC2, 0xCD, 0x38, 0x30])
    r[9:9 + len(code)] = bytes(code)
    return r


def crt(hw, exrom, game, chips):
    d = bytearray(b'C64 CARTRIDGE   ' + bytes([0, 0, 0, 0x40, 1, 0, hw >> 8, hw & 255, exrom, game]))
    d += bytes(6) + b'SIMTEST'.ljust(32, b'\0')
    assert len(d) == 0x40
    for bank, addr, data in chips:
        n = len(data)
        d += b'CHIP' + (n + 16).to_bytes(4, 'big') + bytes([0, 0]) + bank.to_bytes(2, 'big')
        d += addr.to_bytes(2, 'big') + n.to_bytes(2, 'big') + data
    return d


def banked(n, high, first):
    chips = []
    for b in range(n):
        l = first if b == 0 else rom()
        l[0x1FFF] = marker(b)
        chips.append((b, 0x8000, l))
        if high:
            h = rom()
            h[0x1FFF] = marker(b, True)
            chips.append((b, 0xA000, h))
    return chips


def cmp_high(at):
    """Compare $BFFF with the bank 0 marker, then report."""
    c = [0xA2, 0x00, 0xAD, 0xFF, 0xBF, 0xC9, 0xA5]
    o = ok(at + len(c) + 2)
    return c + [0xD0, len(o)] + o + fail(at + len(c) + 2 + len(o))


def easyflash(n):
    chips = banked(n, True, rom())
    pre = lda_sta(0x37, 0x01) + lda_sta(0x2F, 0x00) + lda_sta(0x07, 0xDE02)   # 16K mode
    h = chips[1][2]
    code = copy_run(0xE000, bank_check(RAMCODE, n, True, pre))
    h[0:len(code)] = bytes(code)
    h[0x1FFA:0x1FFF] = bytes([0x00, 0xE0, 0x00, 0xE0, 0x00])       # $1FFF keeps the bank marker
    return chips


def zaxxon(wait_key):
    """4K ROML seen twice; reading $8000-$8FFF / $9000-$9FFF selects ROMH bank 0 / 1, so the check runs from RAM.
    With wait_key, the cartridge sets $02A9 and waits for the KERNAL to return a J first."""
    tests = [(0, 0x8000, 0xA000, 0xC0), (0, 0x8000, 0xBFFF, 0xA5), (1, 0x9000, 0xA000, 0xC1), (1, 0x9000, 0xBFFF, 0xA4)]
    chk, size = [], 12 * len(tests)
    okc = ok(RAMCODE + size)
    for bank, sel, a, v in tests:
        chk += [0xA2, bank, 0xAD] + lo_hi(sel) + [0xAD] + lo_hi(a) + [0xC9, v, 0xD0]
        chk += [size + len(okc) - (len(chk) + 1)]
    chk += okc + fail(RAMCODE + size + len(okc))
    pre = INIT + lda_sta(0x01, SIG + 2) + [0x20, 0xE4, 0xFF, 0xC9, 0x4A, 0xD0, 0xF9] if wait_key else []
    h = [rom(), rom()]
    for b in (0, 1):
        h[b][0], h[b][0x1FFF] = 0xC0 + b, marker(b, True)
    lo = cbm80(rom(0x1000), pre + copy_run(0x8009 + len(pre), chk))
    return crt(18, 0, 0, [(0, 0x8000, lo), (0, 0xA000, h[0]), (1, 0xA000, h[1])])


# sets the machine up through the KERNAL and waits for its IRQ, as real games do
INIT = [0x78, 0xA2, 0xFF, 0x9A, 0xD8, 0x20, 0x84, 0xFF, 0x20, 0x87, 0xFF, 0x20, 0x8A, 0xFF,
        0x20, 0x81, 0xFF, 0x58, 0xA5, 0xA2, 0xC5, 0xA2, 0xF0, 0xFC]


def save(name, d):
    open(os.path.join(out, name + '.hex'), 'w').write(''.join('%02x\n' % v for v in d))
    open(os.path.join(out, name + '.crt'), 'wb').write(d)


def main():
    os.makedirs(out, exist_ok=True)
    c = {}
    c['k8'] = crt(0, 0, 1, [(0, 0x8000, cbm80(rom(), INIT + ok(0x8009 + len(INIT))))])
    lo, hi = cbm80(rom(), cmp_high(0x8009)), rom()
    hi[0x1FFF] = 0xA5
    c['16k_1chip'] = crt(0, 0, 0, [(0, 0x8000, lo + hi)])
    c['16k_2chip'] = crt(0, 0, 0, [(0, 0x8000, lo), (0, 0xA000, hi)])
    u = rom()
    code = [0x78] + ok(0xE001)
    u[0:len(code)] = bytes(code)
    u[0x1FFA:0x2000] = bytes([0x00, 0xE0] * 3)
    c['ultimax'] = crt(0, 1, 0, [(0, 0xE000, u)])
    for name, hw, n, game in (('ocean128', 5, 16, 0), ('ocean512', 5, 64, 1), ('gs', 15, 8, 1),
                              ('mdesk64', 19, 8, 1), ('mdesk1m', 19, 128, 1), ('rgcd', 57, 8, 1), ('gmod2', 60, 64, 1)):
        if hw == 15:            # C64GS: the bank is the address written, not the data
            pre, chk = (), None
            r = [0xA2, 0x00, 0x9D, 0x00, 0xDE, 0x8A, 0x49, 0x5A, 0xCD, 0xFF, 0x9F, 0xD0, 0x00, 0xE8, 0xE0, n, 0xD0, 0xF0]
            o = ok(RAMCODE + len(r))
            r[12] = len(r) + len(o) - 13
            chk = r + o + fail(RAMCODE + len(r) + len(o))
        else:
            chk = bank_check(RAMCODE, n, False)
        c[name] = crt(hw, 0, game, banked(n, False, cbm80(rom(), copy_run(0x8009, chk))))
    for name, n in (('ef8', 8), ('ef64', 64)):
        c[name] = crt(32, 1, 0, easyflash(n))
    for name, hw, chips in (('ar', 1, 4), ('epyx', 10, 1)):
        c[name] = crt(hw, 0, 1, [(b, 0x8000, cbm80(rom(), [0x78] + ok(0x800A))) for b in range(chips)])
    c['fc3'] = crt(3, 0, 0, [(b, 0x8000, lo + hi) for b in range(4)])
    c['zaxxon'] = zaxxon(False)
    for name, d in c.items():
        save(name, d)
    save('zaxxon_key', zaxxon(True))      # for `make osk`, not in the list
    open(os.path.join(out, 'list'), 'w').write('\n'.join('%s %d' % (k, len(v)) for k, v in c.items()) + '\n')
    print('cartridges:', ' '.join(c))


main()
