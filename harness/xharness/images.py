"""Frame images: read BMP (24/32-bit) and PNG (8-bit gray/RGB/RGBA, not interlaced), compare, write a diff BMP.
Standard library only, so the harness runs anywhere a port's CI does."""
import struct
import zlib


class Picture:
    __slots__ = ("width", "height", "rgb")   # rgb: bytes, 3 per pixel, rows top to bottom

    def __init__(self, width, height, rgb):
        self.width, self.height, self.rgb = width, height, rgb


def read_bmp(data):
    if data[:2] != b"BM":
        raise ValueError("not a BMP")
    off = struct.unpack_from("<I", data, 10)[0]
    w, h, planes, bpp, comp = struct.unpack_from("<iiHHI", data, 18)
    if bpp not in (24, 32) or comp not in (0, 3):
        raise ValueError(f"BMP: only 24/32-bit uncompressed are read ({bpp} bpp, compression {comp})")
    top_down = h < 0
    h = abs(h)
    step = bpp // 8
    stride = (w * step + 3) & ~3
    out = bytearray(w * h * 3)
    for y in range(h):
        src = off + (y if top_down else h - 1 - y) * stride
        row = data[src:src + w * step]
        if len(row) < w * step:
            raise ValueError("BMP: pixel data is truncated")
        o = y * w * 3
        out[o:o + w * 3:3] = row[2::step]
        out[o + 1:o + w * 3:3] = row[1::step]
        out[o + 2:o + w * 3:3] = row[0::step]
    return Picture(w, h, bytes(out))


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def read_png(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, hdr = 8, [], None
    while pos < len(data):
        n, kind = struct.unpack_from(">I4s", data, pos)
        body = data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            break
        pos += 12 + n
    if not hdr:
        raise ValueError("PNG: no IHDR")
    w, h, depth, color, _, _, interlace = hdr
    channels = {0: 1, 2: 3, 6: 4}.get(color)
    if depth != 8 or channels is None or interlace:
        raise ValueError("PNG: only 8-bit gray/RGB/RGBA without interlace are read")
    raw = zlib.decompress(b"".join(idat))
    stride = w * channels
    prev = bytearray(stride)
    out = bytearray(w * h * 3)
    p = 0
    for y in range(h):
        f = raw[p]
        line = bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        for i in range(stride):
            a = line[i - channels] if i >= channels else 0
            b = prev[i]
            c = prev[i - channels] if i >= channels else 0
            if f == 1:
                line[i] = (line[i] + a) & 0xFF
            elif f == 2:
                line[i] = (line[i] + b) & 0xFF
            elif f == 3:
                line[i] = (line[i] + ((a + b) >> 1)) & 0xFF
            elif f == 4:
                line[i] = (line[i] + _paeth(a, b, c)) & 0xFF
        o = y * w * 3
        if channels == 1:
            out[o:o + w * 3:3] = line
            out[o + 1:o + w * 3:3] = line
            out[o + 2:o + w * 3:3] = line
        else:
            for k in range(3):
                out[o + k:o + w * 3:3] = line[k::channels]
        prev = line
    return Picture(w, h, bytes(out))


def read(path):
    with open(path, "rb") as f:
        data = f.read()
    return read_png(data) if data[:4] == b"\x89PNG" else read_bmp(data)


def write_bmp(path, pic):
    stride = (pic.width * 3 + 3) & ~3
    pixels = bytearray()
    for y in range(pic.height - 1, -1, -1):
        row = pic.rgb[y * pic.width * 3:(y + 1) * pic.width * 3]
        bgr = bytearray(len(row))
        bgr[0::3], bgr[1::3], bgr[2::3] = row[2::3], row[1::3], row[0::3]
        pixels += bgr + b"\0" * (stride - len(row))
    head = struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, pic.width, pic.height, 1, 24, 0, len(pixels), 2835, 2835, 0, 0)
    with open(path, "wb") as f:
        f.write(head + info + pixels)


class Diff:
    __slots__ = ("pixels", "changed", "max_delta", "mean_delta", "image")

    @property
    def changed_pct(self):
        return 100.0 * self.changed / self.pixels if self.pixels else 0.0


def compare(a, b, threshold=16):
    """A pixel counts as changed when any channel differs by more than threshold (0-255). The diff image shows
    changed pixels in red over a dimmed copy of b."""
    if (a.width, a.height) != (b.width, b.height):
        raise ValueError(f"sizes differ: {a.width}x{a.height} vs {b.width}x{b.height}")
    d = Diff()
    d.pixels = a.width * a.height
    d.changed = d.max_delta = 0
    total = 0
    out = bytearray(len(b.rgb))
    ra, rb = a.rgb, b.rgb
    for i in range(0, len(ra), 3):
        m = max(abs(ra[i] - rb[i]), abs(ra[i + 1] - rb[i + 1]), abs(ra[i + 2] - rb[i + 2]))
        total += m
        if m > d.max_delta:
            d.max_delta = m
        if m > threshold:
            d.changed += 1
            out[i], out[i + 1], out[i + 2] = 255, 0, 0
        else:
            g = (rb[i] + rb[i + 1] + rb[i + 2]) // 9
            out[i] = out[i + 1] = out[i + 2] = g
    d.mean_delta = total / d.pixels if d.pixels else 0.0
    d.image = Picture(b.width, b.height, bytes(out))
    return d
