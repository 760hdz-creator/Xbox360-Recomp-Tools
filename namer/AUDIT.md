# License and data audit

MIT licensed. Checked before publishing:

**Code.** Written for this repo. `xnamer/strings.py` and the `annotate` command are rewrites of
`tools/name_transfer.py` and `tools/guest_names.py` from 8gram Labs' Splinter Cell: Blacklist 360 port (same author,
history shows only 8gram Labs). The instruction decoding is a few PowerPC opcode tests written from the PowerPC
architecture manual. No third-party code; no dependencies outside the Python standard library.

**Data shipped.** `xnamer/rules.json` holds XDK API and kernel import names (the console's public interface),
Xbox 360 hardware register addresses and plain descriptions. `xnamer/signatures.json` holds SHA-1 prefixes of
masked instruction words, which cannot be turned back into code. No game code bytes, game strings or game symbol
names are in this repository. The titles listed under `checked` are where a rule was confirmed, by name only.

**Not shipped.** The reference files and name lists used to measure accuracy (from the ports' own analysis) stay
local, as the README asks users to do with theirs.
