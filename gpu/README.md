# GPU tools: look inside the Xbox 360 graphics data

When a port draws something wrong, the cause is usually in the data the game hands the Xbox 360's graphics chip
(Xenos): a texture read with the wrong format, memory laid out in the chip's tiled order, or a command the renderer
skips. These tools turn that raw data into something you can read and look at, without running the game.

```
py -I xgpu.py fetch D0 D1 D2 D3 D4 D5
py -I xgpu.py texture DUMP --fetch D0 D1 D2 D3 D4 D5 [--dump-base ADDR] [--out texture.bmp]
py -I xgpu.py untile DUMP --width W --height H --bpp N [--pitch P] --out linear.bin
py -I xgpu.py pm4 DUMP [--little-endian] [--start DWORD] [--count N]
py -I xgpu.py chain LOG [--frame G] [--problems] [--draw N] [--html OUT.html [--images DIR]]
```

Python 3.8+, standard library only.

## What each command does

**`fetch`** explains a texture setting. The game describes each texture to the chip with six numbers (a *fetch
constant*, registers `0x4800 + slot * 6`), and a port's logs often print them. This command spells them out:
format, size, where it sits in memory, whether it is tiled, byte order, colour channel order, and mip levels.

```
format    k_DXT1 (18)  [can decode]
size      256 x 128  2D
memory    base 0x0ABCD000  pitch 256  tiled  endian 8in32
mips      max level 0  mip base 0x00000000
swizzle   xyz1  (output r g b a from source components)
```

**`texture`** turns a memory dump into a picture (BMP). Give it the dump and the six fetch numbers. If the dump
starts somewhere other than the texture, add `--dump-base` with the dump's start address and the texture is found
inside it. It undoes the tiling and byte swapping, and decodes `k_8`, `k_8_8_8_8`, DXT1, DXT2/3 and DXT4/5.

**`untile`** puts the elements of any tiled surface back in plain row order, for formats `texture` doesn't
decode. You can then open the result in an image tool as raw data.

**`pm4`** lists the commands in a dump of the GPU's command buffer (the ring buffer or an indirect buffer). It
shows register writes (shader constants by name, like `fetch constant 3.1`), draws with their primitive type and
index count, shader loads and jumps to other buffers. Guest memory is big-endian; use `--little-endian` if the
port already swapped it.

**`chain`** is for water, reflections, shadows, glow and other effects that draw into a hidden image first.
On the 360 every one of those works the same way. The game draws into the chip's fast on-chip memory (EDRAM),
copies the result out to a texture (a *resolve*), and later draws read that texture. Water reads the mirrored
scene; a shadow pass reads the shadow map. When the effect looks wrong, one link in that chain is usually broken.
`chain` reads a per-draw trace log and shows every link:

```
resolve #40 after draw 477: surface 0A000280 -> 009F5000 k_8_8_8_8 1216x720, rect 0,0-640,720
    drawn by: 179-475
    read by:  551
    note    draw 551: reads it as k_24_8_FLOAT, copy is k_8_8_8_8 (same bytes per texel: a reinterpretation, ...)
```

It flags what looks broken:

- PROBLEM: the port didn't tie a texture read to the copy, so it reads stale memory and you see black or old
  pictures. Also: a read with a different size per texel or a different size than the copy, or a read starting
  in the middle of a copy.
- check: nothing drew into the image before the copy, a copy no draw reads in this frame or the next, or a copy
  overwritten before anyone reads it. These are sometimes on purpose (the CPU reads a tiny copy for auto
  exposure), so check them, don't assume.

It knows the normal patterns and doesn't flag them:
- A downsample chain (512x256, 256x128, ...) is the mip levels of one texture.
- A screen drawn in column tiles is copied tile by tile into one texture.
- The resolve width is the 32-aligned pitch (1216 for a 1200-wide screen).
- A copy read a frame later is fine, and so is a depth copy read back as `k_24_8`.

`--draw N` follows one draw backwards: what it reads, which copy that came from, which draws filled that copy, and
what those draws read. Point it at the draw that looks wrong on screen.

`--html` writes a page with the same report. Give it `--images` with a folder of per-resolve pictures and each
copy appears next to its links, so you can see which copy is empty, stale or upside down. Pictures are matched by
their address. Pictures from a different run of the game may not match that frame.

**The trace log.** The lines come from the port's renderer. Project Blacklist 360 writes them when run with
`SCDA_TRACE_RESOLVE=<present number>`, and the pictures with `SCDA_DUMP_RESOLVES=<folder>`. Another port can
print the same four line types:

```
[rtrace] present #<n> guest frame <g>
[rtrace] draw <i> vs <hash> ps <hash> rt <surface>/<...>
[rtrace] draw <i> slot <s> fetch <addr> fmt <f> <w>x<h>x<d> ... resolve <w>x<h> fmt <f>      (resolve 0x0: not tied)
[rtrace] resolve @draw <i> ctrl <c> src <s> surf <surface> -> dest <addr> fmt <f> <w>x<h> rect <x0> <y0> <x1> <y1>
```

Draw numbers count from the start of the guest frame. Resolve `@draw` numbers count from the start of each
partial present, the way Blacklist 360 prints them, and `chain` lines them up.

Checked on a real Blacklist 360 trace (231 frames, about 810 draws and 54 resolves each). It reports no PROBLEM
lines, and the three tiny unread copies and one overwritten copy it marks as checks are worth a look. It doesn't
yet explain the pale band in Blacklist 360's open bug list by itself. Run `--draw` on the band's draws to see
which copies they depend on.

## Where the rules come from

The tiling formula, fetch constant layout, DXT decoding and packet format are the ones 8gram Labs' Splinter Cell
ports use in their renderer. That renderer follows Xenia's documentation of the hardware (xenia-project/xenia, BSD).
The tests check the tiling against Xenia's formula written out independently, for every element size.

## Limits

- `texture` decodes the base level of 2D textures. Mip levels, cube faces, 3D textures and textures stored in a
  packed mip tail (16 texels or less) are not handled yet; `fetch` still reports them.
- `pm4` names shader constant registers only; other registers print as numbers.
- `chain` sees what the trace prints: a mip level read through its own address (not the first copy's) or a read
  of a copy by the CPU is invisible to it.

## Tests

```
py -I -m unittest discover -s gpu/tests
```
