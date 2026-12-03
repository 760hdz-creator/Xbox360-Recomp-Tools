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
2. [ ] Seam: include/xr/config.h (XrTitleConfig: image size/hash, save root, language, hooks) replacing
       settings.h / prompts.h / hardcoded guest addresses (memory.cpp Gear tags, xma_blacklist, image_loader)
3. [ ] Neutral names: XR_IMPORT (SCDA_IMPORT kept as alias), env XR_* with SCDA_* fallback (XrEnv)
4. [ ] CMake: static lib xr_runtime, XR_GENERATED_DIR (ppc_config.h + ppc_context.h), FFmpeg optional
5. [ ] Tests build + pass (known crash after guest_heap_reuses_and_coalesces_freed_ranges: fix or quarantine)
6. [ ] tools/gen_import_stubs.py skips imports the library implements
7. [ ] Proof: local clone of BL in scratch linking the lib, BL_GENERATED -> original generated/ (read only)
8. [ ] README, THIRD_PARTY_NOTICES, push to GitLab + forge + GitHub, homepage card, pitfalls cross-link

## Now
Step 2.
