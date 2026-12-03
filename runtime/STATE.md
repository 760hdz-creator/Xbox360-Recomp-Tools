# STATE — Xbox360-Recomp-Runtime (shared runtime library, tool #1)

Read this first when resuming. Keep under 50 lines.

## Goal
One MIT library with the Xbox 360 kernel/XAM HLE that any XenonRecomp port can link, so a fix reaches every game.
v1 scope: kernel, XAM, file system, content/saves, input (pad), XMA + XAudio, fibers, memory, threads/title lifecycle.
Out of v1: renderer/GPU, Xenos translator, overlay/ImGui, settings UI, updater, prompts, online (TTT2-derived, license unknown).

## Source
- Snapshot of `G:\Project Blacklist 360` runtime at commit 6069daf (git archive, not the working tree: another
  session is live there). Fresh git history. Never edit the game repos from this work.
- Backlog: kernel/XAM fixes that exist in SCDA (C:\SCDA-Recomp) or Conviction (G:\Project Zero\fresh) but not
  in BL get backported later, one by one. SCDA: do-not-push rule still stands.

## License
MIT (user's choice, 2026-12-02). Audit vs UnleashedRecomp (GPL-3.0) done: 0 copied runs, see AUDIT.md.
Only author of the runtime in all three repos: 8gram Labs.

## Plan (ETA total ~8-10 h of work)
1. [x] Repo skeleton, files copied (62 files)
2. [x] Seam: include/xr/config.h (XrTitleConfig + hooks) replaces settings.h / prompts.h / BL guest addresses
3. [x] Neutral names: XR_IMPORT (SCDA_IMPORT alias), env XR_* with SCDA_* fallback (XrEnv)
4. [x] CMake: xr_core (HLE) + xr_runtime (+ guest memory), XR_GENERATED_DIR or XR_XENON_DIR, FFmpeg optional
5. [x] Tests 76/76 (old suite crash: memory logs read guest r1+88 with r1=0; fixed). Commit 260ce37
6. [x] tools: gen_import_stubs.py skips library imports (BL: 178 of 358 in lib); list_imports.py takes args (BL output identical)
7. [x] Proof: BL 6069daf clone (scratch) links blacklist.exe against the lib; 20 runtime files removed, game
       config = examples/blacklist_hooks.cpp. Not run (no game windows without asking; other session owns BL)
8. [x] Published 2026-12-02: GitLab + forge + GitHub, homepage card, pitfalls cross-link, release-sync REPOS

## Now
v0 published. Next: switch Blacklist 360 itself over (needs user OK + boot test; tools/port_blacklist.py), then
backport SCDA/Conviction kernel/XAM fixes missing from BL. Proof rebuild: port_blacklist.py on a fresh BL clone,
junction external -> BL external, build, then delete the junction LINK ONLY ((Get-Item ...).Delete()).
Game wiring: XrConfig() fields/hooks, XrInitGuestMemory, XrInitDataImports(table), RuntimeLogOpen,
XrSwitchToFiber (xr/fibers.h), g_contentDir/g_profileDir. Renderer keeps its own g_physicalViewsCommitted.
