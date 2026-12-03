# MemTrack: who holds the guest heap

A recompiled Xbox 360 game runs out of memory differently from the console: a missing free, a cache that grows
because a host call returns too fast, or a streaming system that never sees memory pressure. MemTrack answers
"which code holds the memory right now" for any title. You describe the title's allocators in a small JSON file,
and the generator writes the hooks.

- `include/xmt/memtrack.h`: the tracker core, header-only, without a recompiler dependency. It holds live blocks by
  caller chain, the peak, live MB per tag (memory category) and report lines.
- `memtrack_gen.py`: reads `memtrack.json` and writes the `PPC_FUNC` hooks for the title's malloc, free and realloc
  functions.
- `memtrack_report.py`: reads a run log and prints the timeline and the chains holding the most memory, named with
  the [Namer](../namer/)'s names.

It works with ports built on the [runtime](../runtime/), or any port whose header provides `PPC_FUNC`,
`GuestLoad32` and `RuntimeLog`.

## Use

1. Find the title's allocator entry points: the functions every heap allocation ends in. Most engines have one
   allocator object with a vtable (malloc, realloc, free). Note which registers hold the size, the pointer and the
   tag (category, or the allocator object). Note the address ranges of the wrappers around them.
2. Write `memtrack.json`. The format is documented at the top of `memtrack_gen.py`; a full example with two levels
   (engine heap and page manager) is in [examples/blacklist.json](examples/blacklist.json).
3. Generate the hooks and add them to the port's build, next to the recompiled code:
   ```
   py -I memtrack_gen.py memtrack.json --out src/memtrack_hooks.cpp
   ```
   Add `memtrack/include` to the include path. Each hook replaces XenonRecomp's weak `__imp__sub_X`. A function
   the port already hooks cannot be hooked here too; the linker reports the duplicate.
4. Run with `XR_MEMTRACK=1` (or the `env` name in the config; `SCDA_` works too). With the variable unset, the
   hooks only call through.
5. Read the log:
   ```
   py -I memtrack_report.py run.log --names names.json --budget 512
   ```

## What the log shows

```
[memtrack] 40 s: live 301 MB peak 312 MB blocks 51234 | tags 12:140 3:88 ...
[memtrack]   8243A1C0 <- 82431F08 <- 8240E770 tag 12: live 96.0 MB peak 96.0 MB total 97.5 MB blocks 12
[memtrack] + 825F0C34 <- 825EF9A0 <- 00000000 tag 3: live 1.0 MB peak 4.0 MB total 812.0 MB blocks 2
[memtrack] crossed 512 MB at 95 s: ...      top 25 chains when live memory passes 256/384/512/768/1024 MB
```

A chain is the three nearest return addresses outside the allocator's wrappers, found by walking the guest stack.
Lines with `+` are the chains that allocated the most in total (churn). The report names each address
`ADDRESS function+0xOFFSET`.

A retail Xbox 360 has 512 MB for everything, so `--budget 512` (the default) picks the first report past it.

## Checked on a real port

The example config describes Splinter Cell: Blacklist's engine heap and page manager. Its generated hooks use the
same registers and give the same log format as the port's hand-written tracker, and `memtrack_report.py`
prints the same report as the port's own script on a real run log.

## Tests

```
py -I -m unittest discover -s memtrack/tests
memtrack\tests\build_tests.bat [XenonRecomp checkout]
```

`build_tests.bat` builds and runs the C++ core tests (14 checks). With a XenonRecomp checkout, it also compiles
the generated example hooks against `runtime/`.
