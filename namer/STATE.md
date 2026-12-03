# Xbox360-Recomp-Namer: state

Tool #3 of the shared Xbox 360 recomp tools (user chose on 2026-12-02: XDK namer + generic name-transfer tools,
no game data, own repo, MIT). Replaces the original "UE3 signature pack" idea: none of the 8gram Labs titles is
stock UE3, and the only real names come from PS3 symbols, which must not be published.

## Done
- namer.py scan / transfer / strings / annotate / signature; xnamer/ package; 10 unit tests (synthetic images).
- Verified on the SCDA, Conviction and Blacklist 360 ports (local checkouts):
  all hand-found XDK functions named, --hooks equals the hand-written hooks (BL, SCDA).

## Next ideas
- More rules (CRT: memcpy/memset by shape; XAPI file I/O wrappers by import order); more signatures as ports find
  functions. Use `namer.py signature` and add the title to `checked`.
