"""Per-function features that survive between titles: kernel imports called, hardware registers touched, a hash
of the code with addresses masked out, and outgoing calls in order.

None of these carry the title's own bytes or text: an import name is the console's public API, a register address
is hardware, and the hash is one-way. That is what lets a rule set or a signature list be shared.
"""
import hashlib
import struct

# D-form instructions whose 16-bit immediate is an address part or a data offset: masked in the hash unless the
# base register is r1 (stack offsets are part of the function's shape, addresses are not).
D_FORM = {14, 15, 24, 25, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54,
          55}
LOADS_STORES = {32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55}
# Xbox 360 MMIO (GPU, XMA, other devices) sits in 0x7FC00000-0x7FFFFFFF.
MMIO_LO, MMIO_HI = 0x7FC00000, 0x80000000


class Features:
    __slots__ = ("start", "size", "calls", "imports", "tail_import", "mmio", "addresses", "hash")

    def __init__(self, start, size):
        self.start, self.size = start, size
        self.calls = []        # (kind "bl"/"b", target, site) for branches leaving the function, in order
        self.imports = []      # import names called (bl or b), in order
        self.tail_import = None  # import reached by a final tail branch
        self.mmio = set()      # MMIO register addresses built (lis + offset)
        self.addresses = set()  # every lis-built address (for string anchors)
        self.hash = ""

    def as_dict(self):
        return {"size": self.size, "imports": self.imports, "tail_import": self.tail_import,
                "mmio": sorted(f"{a:08X}" for a in self.mmio), "hash": self.hash}


def extract(image, start):
    end = image.end(start)
    f = Features(start, end - start)
    masked = []
    hi = {}   # register -> value from lis, or lis + addi
    last_branch_target = None
    for a in range(start, end, 4):
        w = image.word(a)
        if w is None:
            break
        op = w >> 26
        if op == 18:  # b / bl / ba / bla
            li = w & 0x03FFFFFC
            if li & 0x02000000:
                li -= 0x04000000
            t = (li if w & 2 else a + li) & 0xFFFFFFFF
            link = bool(w & 1)
            if not (start <= t < end):
                f.calls.append(("bl" if link else "b", t, a))
                if t in image.imports:
                    f.imports.append(image.imports[t])
            last_branch_target = None if link else t
            masked.append(w & 0xFC000003)
            hi.clear()
            continue
        if op == 16 or (op == 19 and ((w >> 1) & 0x3FF) in (16, 528)):
            hi.clear()
            last_branch_target = None
        rd, ra, imm = (w >> 21) & 31, (w >> 16) & 31, w & 0xFFFF
        simm = imm - 0x10000 if imm & 0x8000 else imm
        value = None
        if op == 15 and ra == 0:                      # lis rD, imm
            hi[rd] = (imm << 16) & 0xFFFFFFFF
        elif op == 14 and ra and ra in hi:            # addi rD, rA, simm
            value = (hi[ra] + simm) & 0xFFFFFFFF
            hi[rd] = value                            # keep: a base register for later d(rD) accesses
        elif op == 24 and rd in hi:                   # ori rA, rS, imm
            value = hi[rd] | imm
            hi[ra] = value
        elif op in LOADS_STORES and ra and ra in hi:  # d(rA)
            value = (hi[ra] + simm) & 0xFFFFFFFF
            if op < 36 or op in (40, 41, 42, 43, 46, 48, 49, 50, 51):  # loads overwrite rD
                hi.pop(rd, None)
        elif op in (14, 15, 24, 25) or (op == 31 and rd in hi):
            hi.pop(rd if op != 24 and op != 25 else ra, None)
        if value is not None:
            f.addresses.add(value)
            if MMIO_LO <= value < MMIO_HI:
                f.mmio.add(value)
            elif MMIO_LO >> 2 <= value < MMIO_HI >> 2:
                f.mmio.add(value << 2)   # register index (XAudio: lis/ori 0x1FFA8690, then (index + n) * 4)
        if op in D_FORM and ra != 1:
            w &= 0xFFFF0000
        masked.append(w)
    if last_branch_target is not None and last_branch_target in image.imports:
        f.tail_import = image.imports[last_branch_target]
    f.hash = hashlib.sha1(struct.pack(f">{len(masked)}I", *masked)).hexdigest()[:16]
    return f


def extract_all(image):
    return {s: extract(image, s) for s in image.functions()}
