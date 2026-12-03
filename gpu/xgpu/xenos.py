"""Xenos (Xbox 360 GPU) data: texture fetch constants, 2D tiling, texture formats, PM4 command packets.

Bit layouts and formulas follow 8gram Labs' D3D11 renderer for its Xbox 360 ports (runtime/src/gpu/draw_state.cpp,
command_processor.cpp), which in turn follow Xenia's documentation of the hardware (xenia-project/xenia, BSD).
"""
import struct

# Texture formats (fetch constant dword 1 bits 0-5).
FORMATS = [
    "k_1_REVERSE", "k_1", "k_8", "k_1_5_5_5", "k_5_6_5", "k_6_5_5", "k_8_8_8_8", "k_2_10_10_10",
    "k_8_A", "k_8_B", "k_8_8", "k_Cr_Y1_Cb_Y0_REP", "k_Y1_Cr_Y0_Cb_REP", "k_16_16_EDRAM", "k_8_8_8_8_A", "k_4_4_4_4",
    "k_10_11_11", "k_11_11_10", "k_DXT1", "k_DXT2_3", "k_DXT4_5", "k_16_16_16_16_EDRAM", "k_24_8", "k_24_8_FLOAT",
    "k_16", "k_16_16", "k_16_16_16_16", "k_16_EXPAND", "k_16_16_EXPAND", "k_16_16_16_16_EXPAND", "k_16_FLOAT",
    "k_16_16_FLOAT", "k_16_16_16_16_FLOAT", "k_32", "k_32_32", "k_32_32_32_32", "k_32_FLOAT", "k_32_32_FLOAT",
    "k_32_32_32_32_FLOAT", "k_32_AS_8", "k_32_AS_8_8", "k_16_MPEG", "k_16_16_MPEG", "k_8_INTERLACED",
    "k_32_AS_8_INTERLACED", "k_32_AS_8_8_INTERLACED", "k_16_INTERLACED", "k_16_MPEG_INTERLACED",
    "k_16_16_MPEG_INTERLACED", "k_DXN", "k_8_8_8_8_AS_16_16_16_16", "k_DXT1_AS_16_16_16_16",
    "k_DXT2_3_AS_16_16_16_16", "k_DXT4_5_AS_16_16_16_16", "k_2_10_10_10_AS_16_16_16_16",
    "k_10_11_11_AS_16_16_16_16", "k_11_11_10_AS_16_16_16_16", "k_32_32_32_FLOAT", "k_DXT3A", "k_DXT5A", "k_CTX1",
    "k_DXT3A_AS_1_1_1_1", "k_8_8_8_8_GAMMA_EDRAM", "k_2_10_10_10_FLOAT_EDRAM",
]
ENDIAN = ["none", "8in16", "8in32", "16in32"]
DIMENSION = ["1D", "2D", "3D", "cube"]
SIGN = ["unsigned", "signed", "biased", "gamma"]
CLAMP = ["wrap", "mirror", "clamp_to_last", "mirror_once_to_last", "clamp_half_border", "mirror_once_half_border",
         "clamp_border", "mirror_once_border"]
SWIZZLE = "xyzw01__"   # per output channel: source component, or constant 0 / 1
# Formats decode() turns into pixels: bytes per element (a texel, or a 4x4 block for DXT).
DECODABLE = {2: 1, 6: 4, 18: 8, 19: 16, 20: 16}


def name(fmt):
    return FORMATS[fmt] if fmt < len(FORMATS) else f"format {fmt}"


def decode_fetch(d):
    """Six dwords of a texture fetch constant (registers 0x4800 + slot * 6) -> dict of fields."""
    d0, d1, d2, d3, d4, d5 = (x & 0xFFFFFFFF for x in d)
    t = {"type": d0 & 3}
    if t["type"] != 2:
        t["note"] = "not a texture fetch (type must be 2; 3 is a vertex fetch)"
    t["signs"] = [SIGN[(d0 >> (2 + 2 * i)) & 3] for i in range(4)]
    t["clamp"] = [CLAMP[(d0 >> (10 + 3 * i)) & 7] for i in range(3)]
    pitch = ((d0 >> 22) & 0x1FF) * 32
    t["tiled"] = bool(d0 >> 31)
    t["format"] = d1 & 0x3F
    t["format_name"] = name(t["format"])
    t["endian"] = ENDIAN[(d1 >> 6) & 3]
    t["stacked"] = bool((d1 >> 10) & 1)
    t["base"] = (d1 & 0xFFFFF000) & 0x1FFFFFFF
    t["dimension"] = DIMENSION[(d5 >> 9) & 3]
    if t["dimension"] == "1D":
        t["width"], t["height"], t["depth"] = min((d2 & 0xFFFFFF) + 1, 16384), 1, 1
    elif t["dimension"] == "3D":
        t["width"], t["height"], t["depth"] = (d2 & 0x7FF) + 1, ((d2 >> 11) & 0x7FF) + 1, ((d2 >> 22) & 0x3FF) + 1
    else:
        t["width"], t["height"] = (d2 & 0x1FFF) + 1, ((d2 >> 13) & 0x1FFF) + 1
        t["depth"] = ((d2 >> 26) & 0x3F) + 1   # array layers when stacked; 6 faces for a cube
    t["pitch"] = pitch or t["width"]
    t["integer"] = bool(d3 & 1)
    sw = (d3 >> 1) & 0xFFF
    t["swizzle"] = "".join(SWIZZLE[(sw >> (3 * i)) & 7] for i in range(4))
    t["swizzle_raw"] = sw
    e = (d3 >> 13) & 0x3F
    t["exp_adjust"] = e - 64 if e & 0x20 else e
    t["mip_max_level"] = (d4 >> 6) & 0xF
    t["packed_mips"] = bool((d5 >> 11) & 1)
    t["mip_base"] = (d5 & 0xFFFFF000) & 0x1FFFFFFF
    return t


def fetch_text(t):
    lines = [f"format    {t['format_name']} ({t['format']})" + ("  [can decode]" if t["format"] in DECODABLE else ""),
             f"size      {t['width']} x {t['height']}" + (f" x {t['depth']}" if t["depth"] > 1 else "")
             + f"  {t['dimension']}" + ("  stacked" if t["stacked"] else ""),
             f"memory    base 0x{t['base']:08X}  pitch {t['pitch']}  {'tiled' if t['tiled'] else 'linear'}  "
             f"endian {t['endian']}",
             f"mips      max level {t['mip_max_level']}  mip base 0x{t['mip_base']:08X}"
             + ("  packed tail" if t["packed_mips"] else ""),
             f"swizzle   {t['swizzle']}  (output r g b a from source components)",
             f"signs     {' '.join(t['signs'])}" + ("  integer" if t["integer"] else ""),
             f"clamp     {' '.join(t['clamp'])}",
             f"exp adj   {t['exp_adjust']}"]
    if t.get("note"):
        lines.insert(0, "NOTE      " + t["note"])
    return "\n".join(lines)


def _log2(b):
    return 4 if b >= 16 else 3 if b >= 8 else 2 if b >= 4 else 1 if b >= 2 else 0


def tiled_index(x, y, pitch, log2_bpp):
    """Element index of (x, y) in a tiled 2D surface: 32x32-element macro tiles across the 32-aligned pitch."""
    macro = ((x >> 5) + (y >> 5) * (((pitch + 31) & ~31) >> 5)) << (log2_bpp + 7)
    micro = ((x & 7) + ((y & 6) << 2)) << log2_bpp
    offset = macro + ((micro & ~15) << 1) + (micro & 15) + ((y & 8) << (3 + log2_bpp)) + ((y & 1) << 4)
    b = ((offset & ~511) << 3) + ((offset & 448) << 2) + (offset & 63) + ((y & 16) << 7) + \
        ((((y & 8) >> 2) + (x >> 3)) & 3) * 64
    return (b & 0xFFFFFFFF) >> log2_bpp


def swap_dword(v, endian):
    if endian == 1:
        return ((v >> 8) & 0x00FF00FF) | ((v << 8) & 0xFF00FF00)
    if endian == 2:
        return struct.unpack("<I", struct.pack(">I", v))[0]
    if endian == 3:
        return ((v >> 16) | (v << 16)) & 0xFFFFFFFF
    return v


def untile(data, width, height, bpp, pitch=None):
    """Tiled elements -> linear rows of width elements (bpp bytes each)."""
    pitch = pitch or width
    lg = _log2(bpp)
    out = bytearray(width * height * bpp)
    for y in range(height):
        for x in range(width):
            i = tiled_index(x, y, pitch, lg) * bpp
            out[(y * width + x) * bpp:(y * width + x + 1) * bpp] = data[i:i + bpp]
    return bytes(out)


def _dxt_block(fmt, d):
    color = d if fmt == 18 else d[2:]
    c0, c1, bits = color[0] & 0xFFFF, color[0] >> 16, color[1]
    pal = []
    for c in (c0, c1):
        r, g, b = c >> 11, (c >> 5) & 63, c & 31
        pal.append([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2), 255])
    four = fmt != 18 or c0 > c1
    p2 = [(2 * pal[0][k] + pal[1][k]) // 3 if four else (pal[0][k] + pal[1][k]) // 2 for k in range(3)] + [255]
    p3 = [(pal[0][k] + 2 * pal[1][k]) // 3 if four else 0 for k in range(3)] + [255 if four else 0]
    pal += [p2, p3]
    ab = d[0] | (d[1] << 32)
    a = [ab & 0xFF, (ab >> 8) & 0xFF]
    for i in range(2, 8):
        a.append(((8 - i) * a[0] + (i - 1) * a[1]) // 7 if a[0] > a[1] else
                 ((6 - i) * a[0] + (i - 1) * a[1]) // 5 if i < 6 else 0 if i == 6 else 255)
    out = []
    for i in range(16):
        px = list(pal[(bits >> (i * 2)) & 3])
        if fmt == 19:
            px[3] = ((ab >> (i * 4)) & 15) * 17
        elif fmt == 20:
            px[3] = a[(ab >> (16 + i * 3)) & 7]
        out.append(px)
    return out


def _swizzle(ch, sw):
    out = []
    for i in range(4):
        s = (sw >> (i * 3)) & 7
        out.append(ch[s] if s < 4 else 255 if s == 5 else 0)
    return out


def decode(data, t):
    """Guest bytes starting at the texture's base (t from decode_fetch) -> RGBA bytes, width*height*4.
    Formats: k_8, k_8_8_8_8, DXT1, DXT2_3, DXT4_5 (DECODABLE)."""
    fmt, w, h = t["format"], t["width"], t["height"]
    if fmt not in DECODABLE:
        raise ValueError(f"{name(fmt)}: not decoded (supported: {', '.join(name(f) for f in DECODABLE)})")
    bpp = DECODABLE[fmt]
    lg = _log2(bpp)
    endian = ENDIAN.index(t["endian"])
    block = 4 if fmt in (18, 19, 20) else 1
    pitch = (t["pitch"] + block - 1) // block
    out = bytearray(w * h * 4)

    def element(ex, ey):
        i = (tiled_index(ex, ey, pitch, lg) if t["tiled"] else ey * pitch + ex) * bpp
        return i

    def need(i, n):
        if i + n > len(data):
            raise ValueError(f"the dump ends at 0x{len(data):X}; the texture needs 0x{i + n:X} bytes")

    if block == 4:
        for by in range((h + 3) // 4):
            for bx in range((w + 3) // 4):
                i = element(bx, by)
                need(i, bpp)
                d = [swap_dword(v, endian) for v in struct.unpack_from(f"<{bpp // 4}I", data, i)]
                for k, px in enumerate(_dxt_block(fmt, d)):
                    x, y = bx * 4 + (k & 3), by * 4 + (k >> 2)
                    if x < w and y < h:
                        out[(y * w + x) * 4:(y * w + x) * 4 + 4] = bytes(_swizzle(px, t["swizzle_raw"]))
        return bytes(out)
    for y in range(h):
        for x in range(w):
            i = element(x, y)
            need(i & ~3, 4)
            v = swap_dword(struct.unpack_from("<I", data, i & ~3)[0], endian)
            ch = [v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, v >> 24] if bpp == 4 else \
                [(v >> ((i & 3) * 8)) & 0xFF, 0, 0, 255]
            out[(y * w + x) * 4:(y * w + x) * 4 + 4] = bytes(_swizzle(ch, t["swizzle_raw"]))
    return bytes(out)


# ---- PM4 command packets ----
TYPE3 = {0x10: "NOP", 0x21: "REG_RMW", 0x22: "DRAW_INDX", 0x27: "IM_LOAD", 0x2B: "IM_LOAD_IMMEDIATE",
         0x2D: "SET_CONSTANT", 0x2F: "LOAD_ALU_CONSTANT", 0x36: "DRAW_INDX_2", 0x37: "INDIRECT_BUFFER",
         0x3C: "WAIT_REG_MEM", 0x3D: "MEM_WRITE", 0x3F: "INDIRECT_BUFFER_PFP", 0x45: "COND_WRITE",
         0x54: "INTERRUPT", 0x55: "SET_CONSTANT2", 0x56: "SET_SHADER_CONSTANTS", 0x58: "EVENT_WRITE_SHD",
         0x5A: "EVENT_WRITE_EXT", 0x5B: "EVENT_WRITE_ZPD", 0x60: "SET_BIN_MASK_LO", 0x61: "SET_BIN_MASK_HI",
         0x62: "SET_BIN_SELECT_LO", 0x63: "SET_BIN_SELECT_HI"}
CONST_BASE = [(0x4000, "ALU"), (0x4800, "fetch"), (0x4900, "bool"), (0x4908, "loop"), (0x2000, "register")]
PRIM = {1: "point list", 2: "line list", 3: "line strip", 4: "triangle list", 5: "triangle fan",
        6: "triangle strip", 8: "rectangle list", 0xC: "line loop", 0xD: "quad list", 0xE: "quad strip",
        0xF: "polygon"}
SOURCE = ["DMA", "immediate", "auto", "?"]
REGION = [(0x4000, 0x4800, "ALU constant", 4), (0x4800, 0x4900, "fetch constant", 6),
          (0x4900, 0x4908, "bool constant", 1), (0x4908, 0x4928, "loop constant", 1)]


def reg_name(r):
    for lo, hi, what, per in REGION:
        if lo <= r < hi:
            n = r - lo
            return f"{what} {n // per}.{n % per}" if per > 1 else f"{what} {n}"
    return f"reg 0x{r:04X}"


def packet_dwords(h):
    if h == 0:
        return 1
    ty = h >> 30
    if ty in (0, 3):
        return 2 + ((h >> 16) & 0x3FFF)
    return 3 if ty == 1 else 1


def initiator(v):
    prim = v & 0x3F
    return (f"{PRIM.get(prim, f'prim {prim}')}, {v >> 16} indices, {SOURCE[(v >> 6) & 3]} source"
            + (", 32-bit" if (v >> 11) & 1 else ""))


def walk(dwords, start=0, end=None):
    """Packets in a list of host-order dwords -> [(index, header, payload, text)]."""
    end = len(dwords) if end is None else end
    out = []
    i = start
    while i < end:
        h = dwords[i]
        n = packet_dwords(h)
        p = dwords[i + 1:i + n]
        truncated = i + n > end
        ty = h >> 30
        if h == 0:
            text = "padding"
        elif ty == 0:
            base, one = h & 0x7FFF, (h >> 15) & 1
            regs = [base if one else base + k for k in range(len(p))]
            text = f"type 0: {len(p)} write(s) from {reg_name(base)}" + (" (same register)" if one else "")
            text += "".join(f"\n      {reg_name(r)} = 0x{v:08X}" for r, v in zip(regs[:16], p))
            if len(p) > 16:
                text += f"\n      ... {len(p) - 16} more"
        elif ty == 1:
            text = f"type 1: {reg_name(h & 0x7FF)} = 0x{p[0]:08X}, {reg_name((h >> 11) & 0x7FF)} = 0x{p[1]:08X}" \
                if len(p) == 2 else "type 1 (truncated)"
        elif ty == 2:
            text = "type 2: no-op"
        else:
            op = (h >> 8) & 0x7F
            text = f"type 3: {TYPE3.get(op, f'opcode 0x{op:02X}')} ({len(p)} dwords)" + \
                (" [bin-predicated]" if h & 1 else "")
            if op == 0x2D and p:
                kind = (p[0] >> 16) & 0xFF
                base, what = CONST_BASE[kind] if kind < 5 else (0x4000, f"type {kind}")
                text += f": {len(p) - 1} {what} value(s) from {reg_name(base + (p[0] & 0x7FF))}"
            elif op == 0x22 and len(p) >= 2:
                text += ": " + initiator(p[1]) + (f", indices at 0x{p[2]:08X}" if len(p) >= 3 and ((p[1] >> 6) & 3) == 0
                                                  else "")
            elif op == 0x36 and p:
                text += ": " + initiator(p[0])
            elif op in (0x37, 0x3F) and len(p) >= 2:
                text += f": 0x{p[0] & ~3:08X}, {p[1] & 0xFFFFF} dwords"
            elif op == 0x27 and len(p) >= 2:
                text += f": {'pixel' if p[0] & 1 else 'vertex'} shader at 0x{p[0] & ~3:08X}, {p[1] & 0xFFFF} dwords"
        if truncated:
            text += "  [TRUNCATED: packet runs past the end]"
        out.append((i, h, p, text))
        i += n
    return out
