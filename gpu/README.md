# GPU tools: look inside the Xbox 360 graphics data

When a port draws something wrong, the cause is usually in the data the game hands the Xbox 360's graphics chip
(Xenos): a texture read with the wrong format, memory laid out in the chip's tiled order, or a command the renderer
skips. These tools turn that raw data into something you can read and look at, without running the game.

```
py -I xgpu.py fetch D0 D1 D2 D3 D4 D5
py -I xgpu.py texture DUMP --fetch D0 D1 D2 D3 D4 D5 [--dump-base ADDR] [--out texture.bmp]
py -I xgpu.py untile DUMP --width W --height H --bpp N [--pitch P] --out linear.bin
py -I xgpu.py pm4 DUMP [--little-endian] [--start DWORD] [--count N]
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

## Where the rules come from

The tiling formula, fetch constant layout, DXT decoding and packet format are the ones 8gram Labs' Splinter Cell
ports use in their renderer. That renderer follows Xenia's documentation of the hardware (xenia-project/xenia, BSD).
The tests check the tiling against Xenia's formula written out independently, for every element size.

## Limits

- `texture` decodes the base level of 2D textures. Mip levels, cube faces, 3D textures and textures stored in a
  packed mip tail (16 texels or less) are not handled yet; `fetch` still reports them.
- `pm4` names shader constant registers only; other registers print as numbers.

## Tests

```
py -I -m unittest discover -s gpu/tests
```
