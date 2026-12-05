# Xbox 360 Recomp Pitfalls

A catalog of Xbox 360 kernel, XAM, recompiler, audio and GPU behaviours that broke real static
recompilation ports, and how each was fixed.

Every entry comes from a bug hit while porting a shipped game with XenonRecomp / XenosRecomp style tools:
Splinter Cell: Double Agent, Splinter Cell: Conviction, Splinter Cell: Blacklist and Tekken Tag Tournament 2
(including its Linux build). Each one lists the
**symptom** you would see, the **cause**, the **fix** and a way to **check** it, so you can search for
what your port is doing wrong.

**[Read the catalog: PITFALLS.md](PITFALLS.md)**

Most of these fixes ship as code in [Xbox 360 Recomp Runtime](../../runtime/)
(MIT), the shared kernel/XAM library the same ports use. Link it and you start with them already fixed.

The short version: half of these are an import stubbed as "return success" that never writes its output,
so the game reads stack garbage. Fill out-params the way Xenia does before you move on.

## Contributing

New entries are welcome. Use the same layout:

```
### Short title naming the behaviour

- **Game:** which title hit it
- **Symptom:** what you saw
- **Cause:** what the console does that the port did not
- **Fix:** what changed
- **Check:** how to tell it is fixed
```

Leave out guest function addresses (they only apply to one executable), and never include game files or
code copied from a game.

## Related projects

- [Project Blacklist 360](https://github.com/760hdz-creator/Project-Blacklist-360)
- [SCDA360pcport](https://github.com/760hdz-creator/SCDA360pcport) (Splinter Cell: Double Agent)
- [TCSCC-Recomp](https://github.com/760hdz-creator/TCSCC-Recomp) (Splinter Cell: Conviction)
- [TTT2-Recomp](https://github.com/760hdz-creator/TTT2-Recomp) (Tekken Tag Tournament 2)
- [XenonRecomp](https://github.com/hedge-dev/XenonRecomp) and [XenosRecomp](https://github.com/hedge-dev/XenosRecomp)
- [Xenia](https://github.com/xenia-project/xenia), the reference for most kernel behaviour here

## License

MIT, see [LICENSE](LICENSE).
