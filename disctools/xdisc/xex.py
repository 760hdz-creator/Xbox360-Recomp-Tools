"""XEX2 headers (the part that is never encrypted): title, versions, imports, static libraries, page layout.
Decrypting and decompressing the image itself needs XenonUtils (native/xex_dump)."""
import struct

KEYS = {
    0x000002FF: "resource_info", 0x000003FF: "base_file_format", 0x00010001: "base_reference",
    0x00010100: "entry_point", 0x00010201: "image_base", 0x000103FF: "import_libraries",
    0x00018002: "checksum_timestamp", 0x000183FF: "original_pe_name", 0x000200FF: "static_libraries",
    0x00020104: "tls_info", 0x00020200: "default_stack_size", 0x00020301: "fs_cache_size",
    0x00020401: "default_heap_size", 0x00030000: "system_flags", 0x00040006: "execution_info",
    0x00040201: "title_workspace_size", 0x00040310: "game_ratings", 0x00040404: "lan_key",
    0x000405FF: "xbox360_logo", 0x00E10402: "alt_title_ids", 0x000005FF: "delta_patch_descriptor",
}
ENCRYPTION = {0: "none", 1: "AES"}
COMPRESSION = {0: "none", 1: "basic", 2: "LZX", 3: "delta (patch)"}
PAGE_KIND = {1: "code", 2: "data", 3: "rodata"}


def u16(b, o):
    return struct.unpack_from(">H", b, o)[0]


def u32(b, o):
    return struct.unpack_from(">I", b, o)[0]


def version(v):
    return f"{v >> 28}.{(v >> 24) & 0xF}.{(v >> 8) & 0xFFFF}.{v & 0xFF}"


def name8(b):
    return b.rstrip(b"\0").decode("ascii", "replace")


def parse(b):
    """Header fields as a dict. Raises ValueError for something that is not an XEX2 header."""
    if len(b) < 24 or b[:4] != b"XEX2":
        raise ValueError("not an XEX2 file")
    flags, pe_off, _, sec_off, nopt = struct.unpack_from(">IIIII", b, 4)
    if 24 + nopt * 8 > len(b) or sec_off + 0x184 > len(b):
        raise ValueError("XEX2 header is truncated")
    x = {"module_flags": flags, "header_size": pe_off, "optional": {}}
    opts = x["optional"]
    for i in range(nopt):
        k, v = struct.unpack_from(">II", b, 24 + i * 8)
        opts[k] = v
    if 0x00010100 in opts:
        x["entry_point"] = opts[0x00010100]
    if 0x000003FF in opts:
        o = opts[0x000003FF]
        x["encryption"] = ENCRYPTION.get(u16(b, o + 4), u16(b, o + 4))
        x["compression"] = COMPRESSION.get(u16(b, o + 6), u16(b, o + 6))
    if 0x00040006 in opts:
        o = opts[0x00040006]
        media, v, bv, tid = struct.unpack_from(">IIII", b, o)
        x.update(media_id=media, version=version(v), base_version=version(bv), title_id=tid,
                 disc=b[o + 18], discs=b[o + 19])
    if 0x000005FF in opts:   # .xexp: which version it patches from and to
        o = opts[0x000005FF]
        x["patch_to"], x["patch_from"] = version(u32(b, o + 4)), version(u32(b, o + 8))
    if 0x000183FF in opts:
        o = opts[0x000183FF]
        x["original_pe_name"] = b[o + 4:o + u32(b, o)].split(b"\0")[0].decode("ascii", "replace")
    if 0x000002FF in opts:
        o = opts[0x000002FF]
        x["resources"] = [(name8(n), a, s) for n, a, s in
                          (struct.unpack_from(">8sII", b, o + 4 + r * 16) for r in range((u32(b, o) - 4) // 16))]
    if 0x000200FF in opts:
        o = opts[0x000200FF]
        x["static_libraries"] = []
        for r in range((u32(b, o) - 4) // 16):
            n, a, bb, c, d = struct.unpack_from(">8sHHHH", b, o + 4 + r * 16)
            x["static_libraries"].append((name8(n), f"{a}.{bb}.{c}.{d & 0xFF}"))
    if 0x000103FF in opts:
        o = opts[0x000103FF]
        total, strsz, nstr = struct.unpack_from(">III", b, o)
        names = [s.decode("ascii", "replace") for s in b[o + 12:o + 12 + strsz].split(b"\0") if s][:nstr]
        p, end, libs = o + 12 + strsz, o + total, []
        while p < end:
            size = u32(b, p)
            if size == 0:
                break
            idx, cnt = u16(b, p + 36), u16(b, p + 38)
            libs.append((names[idx] if idx < len(names) else str(idx), version(u32(b, p + 28)),
                         version(u32(b, p + 32)), cnt))
            p += size
        x["import_libraries"] = libs
    s = sec_off
    x["image_size"], x["image_flags"], x["load_address"] = u32(b, s + 4), u32(b, s + 0x10C), u32(b, s + 0x110)
    page = 0x1000 if x["image_flags"] & 0x10000000 else 0x10000
    runs, addr = [], x["load_address"]
    for i in range(u32(b, s + 0x180)):
        if s + 0x184 + i * 24 + 4 > len(b):
            break
        val = u32(b, s + 0x184 + i * 24)
        n, kind = val >> 4, PAGE_KIND.get(val & 0xF, f"?{val & 0xF}")
        if runs and runs[-1][0] == kind and runs[-1][2] == addr:
            runs[-1][2] += n * page
        else:
            runs.append([kind, addr, addr + n * page])
        addr += n * page
    x["sections"] = [tuple(r) for r in runs]
    return x


def report(x):
    out = [f"XEX2 module_flags=0x{x['module_flags']:08X} header_size=0x{x['header_size']:X}"]
    if "title_id" in x:
        out.append(f"title {x['title_id']:08X} media {x['media_id']:08X} version {x['version']} "
                   f"(base {x['base_version']}) disc {x['disc']}/{x['discs']}")
    if "patch_from" in x:
        out.append(f"patch: version {x['patch_from']} -> {x['patch_to']}")
    if "original_pe_name" in x:
        out.append(f"original name: {x['original_pe_name']}")
    if "encryption" in x:
        out.append(f"file format: encryption {x['encryption']}, compression {x['compression']}")
    out.append(f"image: load 0x{x['load_address']:08X} size 0x{x['image_size']:X}"
               + (f" entry 0x{x['entry_point']:08X}" if "entry_point" in x else ""))
    for kind, a, e in x["sections"]:
        out.append(f"  {kind:6} 0x{a:08X}-0x{e:08X} (0x{e - a:X})")
    for n, a, s in x.get("resources", []):
        out.append(f"resource {n:8} 0x{a:08X} size 0x{s:X}")
    if x.get("static_libraries"):
        out.append("static libraries: " + ", ".join(f"{n} {v}" for n, v in x["static_libraries"]))
    for n, v, vmin, cnt in x.get("import_libraries", []):
        out.append(f"imports {n:14} version {v} (min {vmin}), {cnt} records")
    return "\n".join(out)
