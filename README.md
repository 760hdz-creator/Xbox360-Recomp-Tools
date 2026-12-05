# Xbox 360 Recomp Tools

**A toolbox for bringing Xbox 360 games to PC.**

Some people bring old console games to PC by translating the game's original code into code a PC can run. This
is called *static recompilation*, and [XenonRecomp](https://github.com/hedge-dev/XenonRecomp) does it for Xbox 360
games. Translating the code is only the start, though. The game still expects an Xbox around it: its disc, its
memory, its controller, its sound chip and its graphics chip. Getting all of that right takes most of the work.

We ran into the same problems again and again while porting three Splinter Cell games (Double Agent, Conviction and
Blacklist) and Tekken Tag Tournament 2. So we pulled the solutions out of those ports and put them here, so the next port doesn't have to start
from zero.

Everything here is free to use (MIT license). None of it contains game files: you bring your own copy of the game.

> Only download from the official [Forge](https://git.8gramlabs.com/8gramlabs/Xbox360-Recomp-Tools),
> [GitLab](https://gitlab.com/octagram-labs-group/Xbox360-Recomp-Tools) or
> [GitHub](https://github.com/760hdz-creator/Xbox360-Recomp-Tools) repositories (releases pages once there are
> releases), or from recomp launcher sites like [RecompLauncher](https://recomplauncher.com) or
> [Quiver](https://github.com/tgeorgiadis/quiver).

## What's in the box

### Pitfalls: the "we already made these mistakes" list ([docs/pitfalls](docs/pitfalls/))

A plain list of the bugs that broke our ports. Examples: sound that stutters, saves that never show up, a game that
freezes on a loading screen, or graphics that come out black. For each one it tells you what you'll see, why it
happens, and how we fixed it. Read this first; it can save you weeks.

### Runtime: the fake Xbox ([runtime](runtime/))

The translated game still calls the Xbox's own system: "give me memory", "open this file", "is the controller
plugged in?", "play this sound". The runtime answers those calls on a PC, so the game thinks it is still on an Xbox.
It handles memory, threads, files, saves, controllers and the Xbox's compressed audio format (XMA). A new port links
it in and gets all of that working on day one.

### Namer: puts names on mystery code ([namer](namer/))

A translated game is millions of lines of code with no names, just numbers like `sub_8275E178`. Every Xbox game,
though, contains the same building blocks from Microsoft's developer kit. The namer recognizes those blocks and
labels them, so you can see "this is the function that plays sound" instead of a number. It can also copy names
from one game to another game built on the same engine. It even writes the code that connects those functions to
the runtime for you.

### Disc Tools: gets the game off the disc ([disctools](disctools/))

Before you can port a game, you need its files. These tools open Xbox and Xbox 360 disc images, and unpack title
updates and DLC. They also merge games that came on two discs into one folder. Last, they turn the game's main
program (`default.xex`) into the clean, unlocked, updated file the translator needs.

### Test Harness: plays the game for you and checks it ([harness](harness/))

Testing a port by hand gets old fast. The harness starts the game from a saved spot and presses buttons on a script.
It takes screenshots at set moments and compares them with known-good ones. If a change breaks something, like a
crash, a missing message in the log, or a picture that looks different, it tells you right away. It also works in
automatic builds (CI).

### MemTrack: finds what's eating the memory ([memtrack](memtrack/))

A real Xbox 360 has only 512 MB of memory for everything. When a port uses far more than that, or keeps growing
until it crashes, you need to know which part of the game is responsible. MemTrack watches every memory request the
game makes. It then shows you, in plain names, which parts of the game hold the most. You describe the game's
memory system in a small settings file, and it writes the tracking code for you.

### GPU tools: look inside the graphics data ([gpu](gpu/))

When a port draws something wrong, you need to see what the game actually handed the Xbox graphics chip. These
tools read a texture's settings and explain them in plain words. They turn raw graphics memory into a picture you
can open, and list the drawing commands the game sent, step by step. No need to run the game for any of it.

They also help with water, reflections, shadows and glow. Those effects draw a hidden picture first, copy it out,
and then use the copy. The `chain` tool reads the port's log and shows each copy: what drew it, what used it, and
where the chain breaks. It can also make a web page that puts each hidden picture next to that information.

### XMA test bench: checks the game's audio on its own ([xma](xma/))

Xbox 360 games keep their sound in XMA, a compressed format the console decodes with a special chip. When a port's
sound clicks, skips or goes quiet, this bench tells you whether the audio data is broken or the port reads it wrong.
It does this without starting the game. It can also dig the sounds out of a game's sound files, check them, and
save them as WAV files you can listen to.

## For developers

Each folder has its own README with the details, plus tests and notes. The Python tools need Python 3.8 or newer
and nothing else. The runtime builds with CMake, clang-cl and Visual Studio 2022 Build Tools.

Run the tests:

```
py -I -m unittest discover -s namer/tests
py -I -m unittest discover -s disctools/tests
py -I -m unittest discover -s harness/tests
py -I -m unittest discover -s memtrack/tests
py -I -m unittest discover -s gpu/tests
py -I -m unittest discover -s xma/tests
memtrack\tests\build_tests.bat <XenonRecomp checkout>
runtime\build.bat <XenonRecomp checkout>    # then runtime\build\xr_tests.exe (see runtime/README.md)
xma\bench\build.bat <FFmpeg n7.1 build>      # the XMA decoder bench (see xma/README.md)
```

## History

These tools started out as five separate repositories (Xbox360-Recomp-Runtime, -Pitfalls, -Namer, -DiscTools and
-TestHarness). They were moved here with their full history, and the old repositories were removed.

## License

MIT, see [LICENSE](LICENSE). Third-party notices for the runtime: [runtime/THIRD_PARTY_NOTICES.md](runtime/THIRD_PARTY_NOTICES.md).

## Legal

This is an unofficial project. It isn't made, approved or supported by Microsoft. Xbox and Xbox 360 are trademarks
of Microsoft. Game names mentioned here belong to their respective owners.

- **No game files are included.** These tools contain no game code, data, keys or Microsoft SDK files.
- **Use them with games you own.** They are made for porting and studying your own copies. Please don't ask for or
  share game files, disc images or keys here. Those issues will be closed.
- **Rights holders:** if you have a concern, please open an issue or contact the maintainer, and it will be handled
  quickly.
