# Xbox360-Recomp-Tools: state

All shared Xbox 360 recomp tools in one repo (user, 2026-12-03: "combine all in one repo"). Each folder has its own
STATE.md with details.

## Done
- docs/pitfalls, runtime, namer, disctools, harness: merged from their old repos with history (git subtree).
- Old repos: pointer README, archived on Forge, GitLab, GitHub.

## Next
- memtrack/ (#6): config-driven guest heap tracker: memtrack.json -> generated PPC_FUNC hooks, header-only core,
  report tool that names caller chains.
- gpu/ (#7): GPU debug tools for XenosRecomp ports.
- xma/ (#8): offline XMA test bench.
