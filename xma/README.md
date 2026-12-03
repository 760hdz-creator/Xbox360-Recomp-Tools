# XMA test bench: check a game's audio without running the game

Xbox 360 games store most of their sound as XMA, Microsoft's compressed audio format. The console has a chip that
decodes it; a port has to do the same job in software. When the sound in a port clicks, skips, loops wrong or goes
silent, you want to know whether the audio data is broken or the port reads it wrong. Running the whole game every
time to find out is slow, so this bench does it offline, on the audio data alone.

Two tools:

- **`xma_info.py`** (Python, nothing to install) reads XMA data without decoding it. It lists the packets, follows
  the frames from packet to packet, and points out anything that would trip a decoder. It can also search any file,
  like a sound bank, for XMA streams and cut them out.
- **`bench/xma_bench.exe`** decodes a stream with the [runtime](../runtime/)'s XMA decoder, two different ways, and
  compares the results. It can also save the sound as a WAV file you can listen to.

## Getting audio to test

- From a running port: set `XR_DUMP_XMA=<folder>`. The runtime saves each looping sound it plays as
  `loop_ctxN_..._chC_RATE.xma`. The name records the channels and sample rate, and both tools read it.
- From the game's own files: point `scan` at a sound bank and it pulls out every stream it can find:

```
py -I xma_info.py scan Sounds/level1.pk --extract streams/
```

## xma_info.py

```
py -I xma_info.py packets STREAM.xma          # one line per packet header
py -I xma_info.py frames STREAM.xma            # follow every frame; list problems
py -I xma_info.py scan FILE [--extract DIR]    # find XMA streams inside any file
```

`frames` prints the number of frames, how many cross from one packet into the next, and any problem it finds. A
problem is a packet whose header disagrees with the frames actually in it, an impossible frame length, or a stream
that is cut off.

## xma_bench

```
xma_bench STREAM.xma --probe
xma_bench STREAM.xma --channels 2 --rate 32000 [--wav out.wav] [--mode frame|packet|both] [--quiet]
```

- `--probe` tries mono and stereo at the usual sample rates and lists the setups that decode every frame. A raw
  stream doesn't record its own format, and a wrong guess fails almost every frame.
- `--mode both` (the default) decodes the stream twice. One pass uses the runtime's own frame reader, the way the
  console's audio chip reads frames. The other lets FFmpeg find the frames itself. If the two disagree, the
  runtime is reading the stream wrong, and the bench shows the first sample where they differ.
- `--wav` saves the decoded sound.

Build it once (needs Visual Studio 2022 Build Tools, LLVM and a configured FFmpeg n7.1 build, the same one the
runtime uses for XMA; see [runtime/README.md](../runtime/README.md)):

```
xma\bench\build.bat <configured FFmpeg n7.1 build folder>
```

## Checked on real game audio

We took one sound bank from Splinter Cell: Conviction's disc, and `scan` found 323 XMA streams in it. All 323
decode with no errors (stereo, 32 kHz class). On every stream, the runtime's frame reader and FFmpeg's give
exactly the same samples. `xma_info.py` and the C++ reader count the same frames on every stream. No game audio
is included in this repository.

## Tests

```
py -I -m unittest discover -s xma/tests
```

The tests build XMA packets bit by bit, so they need no game files.
