# Xbox 360 Recomp Namer

Names functions in a recompiled Xbox 360 title. After [XenonRecomp](https://github.com/hedge-dev/XenonRecomp) every
function is `sub_8XXXXXXX`; this finds the ones you need to know about first, and copies names in from other builds.

- **`scan`** finds the XDK library code every title links statically (XAPI fibers, VirtualAlloc, XAudio's XMA
  register access, plus 87 to 160 import wrappers in the titles measured) by rules that work in any title. It can also write the
  C++ hooks [Xbox 360 Recomp Runtime](https://github.com/760hdz-creator/Xbox360-Recomp-Runtime) needs, with the
  addresses filled in.
- **`transfer`** copies names from another title or build that shares code: the same engine in a sequel, a
  different title update, a demo.
- **`strings`** copies names from a reference build that has symbols (a PS3 or PC build of the same game) by the
  text strings both builds use.
- **`annotate`** puts the names into crash logs, profiler output and traces: `sub_834ED760` becomes
  `sub_834ED760[SwitchToFiber]`.

Python 3.8 or newer, standard library only. MIT licensed. **It ships no game data**: the rules hold public XDK API
names and hardware register addresses, and the signatures are one-way hashes (no code bytes, no game text).

> Only download from the official [Forge](https://git.8gramlabs.com/8gramlabs/Xbox360-Recomp-Namer),
> [GitLab](https://gitlab.com/octagram-labs-group/Xbox360-Recomp-Namer) or
> [GitHub](https://github.com/760hdz-creator/Xbox360-Recomp-Namer) repositories (releases pages once there are
> releases), or from recomp launcher sites like [RecompLauncher](https://recomplauncher.com) or
> [Quiver](https://github.com/tgeorgiadis/quiver).

## What it needs

- `IMAGE`: the title's flat image, the decrypted and decompressed `default.xex` as loaded at 0x82000000 (the
  input XenonRecomp itself reads).
- `MAPPING`: XenonRecomp's `generated/ppc_func_mapping.cpp`, for function starts and import thunks.

## Finding the XDK functions

```
py -I namer.py scan default.img generated/ppc_func_mapping.cpp --out names.json --hooks xdk_hooks.cpp
```

```
[xnamer] rule VirtualFree: 2 matches, not used
[xnamer] rule XAudio_XmaKickContexts: not in this title
[xnamer] 131161 functions: 166 named {'rule': 5, 'signature': 1, 'wrapper': 160} -> names.json
[xnamer] runtime hooks -> xdk_hooks.cpp
```

A rule names a function only when exactly one function in the title matches it. Two matches mean the rule is not
specific enough there, so nothing gets a wrong name. [`xnamer/rules.json`](xnamer/rules.json) says what each rule
looks for and why:

| Name | Found by |
|-|-|
| `SwitchToFiber` | ends with a tail branch to `KeSetCurrentStackPointers` |
| `DeleteFiber` | its only kernel call is `MmDeleteKernelStack` |
| `VirtualAlloc`, `VirtualFree` | small, only kernel call `NtAllocateVirtualMemory` / `NtFreeVirtualMemory` |
| `XAudio_XmaGetContextArray` | reads XMA register 0x7FEA1800, 24 bytes |
| `XAudio_XmaKickContexts`, `XAudio_XmaLockContexts` | older XAudio: kick / lock registers 0x7FEA1940 / 0x7FEA1A40 |
| `XAudio_XmaUpdateVoiceSets` | newer XAudio: register 0x7FEA1804 under a critical section |
| `XAudio_XmaKickVoiceSet` | newer XAudio, by signature ([`xnamer/signatures.json`](xnamer/signatures.json)) |
| `xapi_<Import>` | the only small function whose only kernel import is `<Import>`; `alias` gives the XDK name it most likely is (`xapi_NtSetEvent` → `SetEvent`) |

`--hooks` writes the matching Xbox 360 Recomp Runtime code: host fibers for `SwitchToFiber`/`DeleteFiber`, the XMA
array and voice-set hooks, and an allocation-tag function that reads `VirtualAlloc`'s caller from its stack frame
(the frame offset is read from the function's prologue). Review it, then add it to the port.

To add a signature for a function you identified: `py -I namer.py signature IMAGE MAPPING 0x8XXXXXXX` prints an
entry for `signatures.json`, and warns if other functions in the title share its hash.

## Copying names from another title

```
py -I namer.py transfer new.img new/ppc_func_mapping.cpp --ref-image old.img --ref-mapping old/ppc_func_mapping.cpp \
    --ref-names old_names.json --out new_names.json
```

Functions whose code is identical (addresses masked out) and unique in both titles are paired first. Then each
identical pair's calls are paired by position: the i-th call in one is the i-th in the other, which reaches
functions that changed a little. Names paired that way are capped at `medium` confidence. `--no-propagate` keeps
identical code only.

## Copying names from a build with symbols

```
py -I namer.py strings default.img generated/ppc_func_mapping.cpp --reference reference.json --out names.json
```

`reference.json` comes from your own analysis of the other build (its symbol table, a map file, a disassembler
export):

```json
{"functions": {"0x00035AD8": {"name": "UFoo::Bar", "strings": ["text the function uses", "..."], "confidence": "strong"}}}
```

A string counts only when at most 3 functions on each side use it; the best candidate must win clearly and not be
claimed by another function. Keep reference files and their output out of public repositories: they hold the
game's names and text.

## Using the names

```
py -I namer.py annotate --names names.json transfer.json < crash.log
```

Later files win when two name the same function.

## Measured on three titles

On Splinter Cell: Double Agent, Conviction and Blacklist (Xbox 360), checked against functions identified by hand
while porting them:

- `scan` rules and signatures named every hand-identified XDK function (fibers, VirtualAlloc, XAudio's XMA
  functions) in the titles that have them, with no wrong names. Its `--hooks` output is the same code as the hooks
  written by hand for Blacklist and Double Agent, including the allocation-tag frame offset. `VirtualAlloc` /
  `VirtualFree` in Double Agent were not identified by hand, so that match is unconfirmed.
- The `xapi_*` wrapper names state only what the code shows (the one small function calling that import). Their
  `alias` names are the usual XDK mapping and were not checked one by one.
- `transfer` from Blacklist to Conviction paired 11,394 functions (8,364 identical, 3,030 through calls). Where
  both titles already had names from another source, 111 of 112 agreed.
- 63 kernel/XAM imports have exactly one wrapper in all three titles.

## Tests

```
py -I -m unittest discover -s tests
```

The tests build small synthetic PowerPC images; no game files needed.

## License

MIT, see [LICENSE](LICENSE). `strings` and `annotate` grew out of tools in 8gram Labs' own ports; nothing is
copied from other projects ([AUDIT.md](AUDIT.md)).
