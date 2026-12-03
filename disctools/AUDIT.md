# License and data audit

MIT licensed. Checked before publishing:

**Code.** `xdisc/` and `disc.py` are rewrites of 8gram Labs' own port scripts (`pe_ppc_inspect.py`,
`disc_merge.py`, `layout_merge.py`, `tools/stfs`), whose history lists only 8gram Labs. The STFS block arithmetic
follows the format as documented by Free60 and implemented in the open-source py360 and Velocity readers; no code
from them is copied. `native/xex_dump.cpp` is 8gram Labs' own tool; it calls XenonRecomp's XenonUtils (MIT,
https://github.com/hedge-dev/XenonRecomp), which is not included here and must be built separately.

**Data.** No game files, no console keys. XEX decryption keys live in XenonUtils, not in this repository. The
byte patterns in `xex_dump.cpp` are the MSVC register save/restore helper instructions XenonRecomp's config asks
for (a few instruction words each), not game code.
