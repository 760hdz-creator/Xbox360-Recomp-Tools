# Xbox 360 recomp pitfalls

Each entry is a kernel, XAM, recompiler, audio or GPU behaviour that broke a real static recompilation
(XenonRecomp + XenosRecomp style), with how it showed up, why, the fix, and a way to check it.

Games: **SCDA** = Splinter Cell: Double Agent, **SCC** = Splinter Cell: Conviction,
**SCB** = Splinter Cell: Blacklist, **TTT2** = Tekken Tag Tournament 2 (TTT2-Recomp, a fork of an existing
XenonRecomp port). Guest function addresses are left out on purpose: they only apply
to one executable.

Contents

- [The pattern behind half of these](#the-pattern-behind-half-of-these)
- [Memory](#memory)
- [Files, saves and content](#files-saves-and-content)
- [XAM and Xbox LIVE](#xam-and-xbox-live)
- [Threads, fibers and TLS](#threads-fibers-and-tls)
- [Recompiler](#recompiler)
- [Audio (XMA)](#audio-xma)
- [GPU (Xenos)](#gpu-xenos)
- [Discs](#discs)
- [Linux and other non-Windows hosts](#linux-and-other-non-windows-hosts)

---

## The pattern behind half of these

**A stub that returns success but never writes its output.** The title then reads whatever was on its
stack, or an untouched buffer, and acts on it. This is the most common cause of "works on Xenia, breaks
here" in this list. Before stubbing an import as `return 0`, check whether it has an output pointer
(an out struct, a `u32*`, a state word inside a buffer) and fill it the way Xenia does.

Entries below that are this pattern: [MmQueryStatistics](#mmquerystatistics-stub-leaves-stack-garbage),
[XMP state](#xmp-status-left-unwritten-mutes-the-music),
[XLiveBase logon id](#xlivebase-polls-stuck-on-a-loading-screen),
[XamUserGetSigninInfo](#xamusergetsignininfo--xamusergetname-left-unwritten),
[profile settings](#unset-profile-settings-must-have-a-null-data-pointer).

---

## Memory

### MmQueryStatistics stub leaves stack garbage

- **Game:** SCDA
- **Symptom:** odd memory decisions at boot; `GlobalMemoryStatus` returns nonsense.
- **Cause:** XAPI `GlobalMemoryStatus` is built on `MmQueryStatistics`. A stub that returns success
  without filling the `MM_STATISTICS` struct hands the title stack garbage.
- **Fix:** fill all 26 big-endian u32 fields with console-like values. `Length` is also an input: the
  caller sets it to 104, and Xenia returns `STATUS_BUFFER_TOO_SMALL` when it differs.
- **Check:** log `GlobalMemoryStatus` results from the title, or compare the struct against Xenia's.

### Title total virtual memory must not be a constant

- **Game:** SCB
- **Symptom:** the game's own allocator (UE3 "Gear") grows by ~515 MB during the campaign load; a later
  load runs out of memory even though the game itself holds ~135 MB.
- **Cause:** `MM_STATISTICS` field +16 (title total virtual bytes) was a constant `0x2FFE0000`
  (~768 MB) taken from Xenia (upstream Xenia uses `0x2FFF0000`). The engine sizes its pool to `total - reserved`, so it believed it had ~768 MB to fill.
- **Fix (workaround that worked for SCB):** report `reserved + free physical bytes`, capped at the old
  constant, so `total - reserved` is the free RAM of a 512 MB console. What the real console reports here
  is not confirmed.
- **Check:** watch the engine's pool size after the first big load, with the constant vs the computed value.

### NtAllocateVirtualMemory must align to the page size, not 64 KB

- **Game:** SCB
- **Symptom:** campaign load goes from 250 MB to 688 MB of guest memory; a later load runs out.
- **Cause:** every request was aligned to 64 KB. The title makes thousands of 4 KB reservations, each
  wasting ~60 KB.
- **Fix:** align to the page size, like the console and Xenia. With base 0, `MEM_LARGE_PAGES` selects
  64 KB pages and everything else 4 KB; with a nonzero requested base, Xenia takes the page size from the
  heap that holds that address.
- **Check:** total reserved bytes after a load, before and after.

### 4 KB-page allocations live in their own low heap

- **Game:** SCB
- **Symptom:** the main heap fills up while low addresses go unused.
- **Cause:** Xenia serves 4 KB-page virtual allocations from a low heap (`0x00000000-0x40000000`, first
  64 KB reserved), separate from the 64 KB-page heap. Putting everything in one heap mixes small
  reservations with large ones.
- **Fix:** serve 4 KB-page requests from a separate low heap and 64 KB-page requests from the main heap.
  SCB's port uses `0x10000000-0x40000000` for the low heap.
- **Check:** log the address range each allocation comes from.

### XamFree must actually free

- **Game:** SCB
- **Symptom:** out of memory after ~7 minutes of play; the heap is left as fragments of 9 KB or less.
- **Cause:** `XamFree` was a no-op. The title `XamAlloc`s and frees ~12 KB blocks constantly.
- **Fix:** return the block to the heap it came from (check that the pointer is the start of an allocation).
- **Check:** live heap size over a long idle run should stay flat.

### MmMapIoSpace must return a real view

- **Game:** SCB
- **Symptom:** audio engine reads decoder state from low memory; XMA voices misbehave.
- **Cause:** the title maps each XMA context's physical address with `MmMapIoSpace` to get an uncached
  view. The stub returned 0.
- **Fix:** return a valid guest view of that physical memory. In SCB's port that is
  `0xA0000000 | (physical & 0x1FFFFFFF)`, because the runtime maps physical memory there; use your own
  runtime's mapping. For the XMA case Xenia returns the source guest address it was given.
- **Check:** the returned view and the context's normal address must show the same bytes.

### NtQueryVirtualMemory stub makes dlmalloc keep every freed large block

- **Game:** SCB
- **Symptom:** the engine allocator takes 514 MB (up to 1.2 GB) from the system while the game never holds
  more than ~136 MB at once; levels run out of memory.
- **Cause:** the engine allocator is dlmalloc. Freeing a large (mmapped) block calls munmap, which first
  asks the page provider (XAPI VirtualQuery, which calls NtQueryVirtualMemory) about the region. A failing
  NtQueryVirtualMemory stub makes munmap return -1, so the block is kept and its pages are never released.
- **Fix:** implement NtQueryVirtualMemory from the runtime's own region table (base, allocation base,
  size, state, protection, type). Measured: peak guest memory 1.2 GB to under 400 MB; new game to
  mission 1 under a hard 512 MB cap.
- **How it was found:** an allocation tracker on the engine's malloc/free/realloc (live, peak and total bytes
  per caller chain), then one on the dlmalloc layer, then following the free path of one large block.
  Worth building early in any port.

---

## Files, saves and content

### FileDispositionInformation (class 13) means delete on close

- **Game:** SCB
- **Symptom:** every boot starts a new game; saves look interrupted.
- **Cause:** the save code deletes a lock file after each save through `NtSetInformationFile` class 13
  (`FileDispositionInformation`, one `u8 DeleteFile`). Unhandled, the lock file stayed and the next boot
  treated the save as unfinished.
- **Fix:** remember the flag per handle and delete the host file (or empty folder) when the handle closes.
  Refuse deletes inside the read-only game folder with `STATUS_ACCESS_DENIED`.
- **Check:** save, quit, relaunch: the lock file must be gone and the save must load. Log unhandled
  `NtSetInformationFile` classes so the next one is easy to spot.

### Empty searches must end the right way

- **Games:** SCDA, SCB
- **Symptom:** save lists hang, loop, or show junk entries when there is nothing to list.
- **Cause:** titles tell "nothing here" apart from errors by the exact return code.
- **Fix:**
  - `NtQueryDirectoryFile` (NTSTATUS): when a file name or mask is given and nothing matches, return
    `STATUS_NO_SUCH_FILE`; once the entries run out, `STATUS_NO_MORE_FILES` (Xenia returns that even on
    a first query with no name). Never list `.` and `..`.
  - `XamEnumerate` (Win32 error code): zero items returns `ERROR_NO_MORE_FILES` with
    `*ItemsReturned = 0`. With an `XOVERLAPPED`, return `ERROR_IO_PENDING` and put the status and count
    in the overlapped result.
  - `XamContentCreateEnumerator` on a missing folder: a valid handle that enumerates nothing, not an error.
- **Check:** boot with no saves folder at all, then with an empty one.

### Unset profile settings must have a null data pointer

- **Game:** SCDA
- **Symptom:** saving fails with "storage device is unavailable".
- **Cause:** the reader only uses its zeroed default when the returned `pbData` is null. A non-null
  pointer with size 0 made the 1000-byte `TITLE_SPECIFIC1-3` blobs empty, and the save path rejects that.
- **Fix:** unset settings return source 0 and a null data pointer, like Xenia. Persist
  `XamUserWriteProfileSettings` per setting id; reads return it with source 2. Take the type from the
  setting id: titles may leave the type byte 0.
- **Check:** save, restart, load.

### Some unset profile settings need the console's default, not "no value"

- **Game:** TTT2
- **Symptom:** controller vibration never happens, even after `XamInputSetState` is wired to the host pad.
- **Cause:** the title reads `XPROFILE_OPTION_CONTROLLER_VIBRATION` (`0x10040003`) at sign-in and turns
  rumble on only when the value is 3. Answering every setting as "no value" reads as 0: rumble off, so the
  title never sends a motor request at all.
- **Fix:** answer that setting with 3 (on) when the profile has no stored value; keep "no value" for the rest
  (see the entry above). `XamInputSetState` also has to be real: store the request per user and apply it
  from the pad thread (`XInputSetState`, or SDL rumble for other pads).
- **Check:** log the first `XamInputSetState` calls in a match: the motor values must be non-zero.

### NT status to Win32 error mapping must be a real table

- **Game:** TTT2 (Linux and Android builds)
- **Symptom:** "Load Error" on a good save; a movie that waits forever after its reader hit the end of the file.
- **Cause:** the runtime called `ntdll!RtlNtStatusToDosError`. Without ntdll (Linux, Android) every status
  became 317 (`ERROR_MR_MID_NOT_FOUND`). The title's `FindNextFile` wrapper needs 18 (`ERROR_NO_MORE_FILES`) at
  the end of the save folder, else it marks the save broken; an end of file must be 38 (`ERROR_HANDLE_EOF`).
- **Fix:** carry an NT status to Win32 error table in the runtime (at least `STATUS_NO_MORE_FILES` 0x80000006
  -> 18, `STATUS_END_OF_FILE` 0xC0000011 -> 38, `STATUS_OBJECT_NAME_NOT_FOUND` 0xC0000034 -> 2,
  `STATUS_OBJECT_PATH_NOT_FOUND` 0xC000003A -> 3). Do not depend on the host's ntdll for guest error codes.
- **Check:** unit-test the table; load a save on a non-Windows build.

---

## XAM and Xbox LIVE

### XLiveBase polls stuck on a loading screen

- **Game:** SCB
- **Symptom:** the game sits forever on a loading screen with an Xbox LIVE notice.
- **Cause:** the title polls `XMsgInProcessCall` app `0xFC` (XLiveBase) messages `0x58004` and
  `0x58023` in a loop. A bare success with the buffer untouched never satisfies it.
- **Fix:** as Xenia's xlivebase app: `0x58004` (logon id) writes 1 to the buffer and succeeds;
  `0x58023` (`XMessageGameInviteGetAcceptedInfo` in Xenia's logs) returns `E_FAIL`. That is Xenia's
  "not implemented" answer, not confirmed console behaviour, but it is what got SCB moving.
- **Check:** log every `XMsgInProcessCall` app/message pair during boot; any pair seen in a tight loop is
  a candidate.

### XMP status left unwritten mutes the music

- **Games:** SCDA, SCC
- **Symptom:** music fades to silence; everything else plays.
- **Cause:** `XMsgInProcessCall(0xFA, 0x70009)` (XMP get status) returned success without writing the
  state, so the title read a stack word as "user soundtrack playing" and faded its music bus to -96 dB.
  `0x7001B` (get playback controller) has the same problem.
- **Fix:** write state idle for `0x70009`; answer "title owns playback" for `0x7001B`.
- **Check:** music still playing two minutes in.

### XamShowKeyboardUI stub: no text ever comes back

- **Game:** TTT2
- **Symptom:** a feature that asks for text with the virtual keyboard (lobby chat) never sends anything; after
  a real keyboard is added, backing out sends the last message again.
- **Cause:** the generated stub returned at once with no text. The title reopens the keyboard after each
  message and sends whatever the buffer holds when it closes.
- **Fix:** copy the title, description and default text, mark the `XOVERLAPPED` pending, show a dialog, then
  write the text into the guest buffer (bounded by its size) and complete with `ERROR_SUCCESS`. On cancel
  complete with `ERROR_CANCELLED` (extended error `HRESULT_FROM_WIN32`). Xenia leaves the buffer alone on
  cancel; TTT2 needed it emptied. Synchronous callers get the default text.
- **Check:** send, cancel, and an over-long text: the buffer must never overflow and a cancel must not resend.

### XamUserGetSigninInfo / XamUserGetName left unwritten

- **Game:** SCC
- **Symptom:** crash right after pressing START on the title screen.
- **Cause:** both were stubs that left the caller's struct as it was.
- **Fix:** zero the 0x28-byte `X_USER_SIGNIN_INFO` (u64 xuid, u32 flags, u32 signin state, u32 guest
  number, u32 sponsor, char name[16]), then fill it for user 0; other slots return no such user (Xenia: HRESULT `0x80070525`).
  `XamUserGetName` writes the profile name, bounded by the caller's buffer length; Xenia returns
  `E_INVALIDARG` for user index 4 or above.
- **Check:** get past "press START".

### Startup notifications

- **Games:** SCDA, SCC, SCB
- **Cause:** many titles wait for system notifications that only arrive at boot on a console.
- **Fix:** as Xenia: the first system listener gets `XN_SYS_UI` on then off, and `XN_SYS_SIGNINCHANGED`
  twice (user mask 1). After a title relaunch, send them again.
- **Check:** log `XNotifyGetNext` calls; a title polling with an empty queue forever is waiting for one.

---

## Threads, fibers and TLS

### Static TLS must come from the XEX header

- **Game:** SCB
- **Symptom:** first crash at boot, dereferencing `-1`.
- **Cause:** the runtime (inherited from another game) used a fixed 0x100-byte TLS area and a `-1` seed.
  SCB has 64 TLS slots and a 0x170-byte static TLS template.
- **Fix:** size and fill static TLS from the XEX `tls_info` header (slot count, raw data address and size,
  data size) for every thread.
- **Check:** compare the TLS layout with the header when bringing up a new game.

### Guest fibers need host fibers

- **Game:** SCB
- **Symptom:** hang or crash on `SwitchToFiber`.
- **Cause:** XAPI fibers save and restore r1, r14-r31, f14-f31 and lr in a fiber struct. A recompiled
  function cannot jump into the middle of another stack frame.
- **Fix:** run each guest fiber on a host (Windows) fiber with its own PPC context. The first switch loads
  r1/r14-r31/f14-f31/lr from the fiber struct and calls lr. `DeleteFiber` must delete the host fiber too.
  Host fibers are this port's choice, not the only way. Fibers also needed `MmCreateKernelStack`, which
  returns the stack top as in Xenia (`MmDeleteKernelStack` returns a status).
- **Check:** count live host fibers over a long run; it should not keep growing.

### Interrupts by polling cost a frame's worth of latency

- **Game:** SCC
- **Symptom:** low frame rate with the GPU and CPU both mostly idle.
- **Cause:** the command processor waits once per frame (`WAIT_REG_MEM`) until D3D's interrupt handler
  acknowledges. The interrupt thread polled every 1 ms and the idle command processor slept 1 ms:
  ~1.8 ms of serial latency per frame.
- **Fix:** deliver interrupts on an event and wake the command processor right after delivery.
  Measured: ~90 to ~110 fps on a benchmark; SCB prologue 4.9 to 23.7 fps together with fence fixes.
- **Check:** profile time spent in the command processor's register wait.
- **Follow-up (SCB, same cause, much bigger):** in UE3 gameplay D3D does this ~110 times a frame (an
  interrupt, then `WAIT_REG_MEM` until the handler clears a word). The idle command processor spun up to
  300 us watching only the ring write pointer, so each round trip cost the whole spin even though the
  handler was long done (~31 ms a frame). The spin must also end on the wake event and when the stalled
  wait's condition holds. Measured: SCB mission 1 19.6 to 30 fps (the game's cap). Count interrupts and
  memory waits per frame: equal counts point here.

---

## Recompiler

### Switch tables must index on the low 32 bits

- **Games:** SCDA, SCC
- **Symptom:** rare access violation far past a jump table, deep in gameplay.
- **Cause:** XenonRecomp emitted `switch (rN.u64)`. Code that loads a 32-bit `-1` with a zero-extending load
  (`lwz`, giving `0x00000000FFFFFFFF`) and then does `addi rN,rN,1` leaves `0x100000000` in the 64-bit
  register, while the guest bounds check (`cmplwi`) only sees the low word: 0. The default case was
  `__builtin_unreachable`, so the host read the table 16 GB past its end.
- **Fix:** switch on `rN.u32` everywhere; make the default case trap instead of unreachable.
- **Check:** grep the generated code for `switch (` on `.u64`.

### Functions reached only through data pointers

- **Game:** SCB
- **Symptom:** "indirect call to unmapped guest address" at boot.
- **Cause:** functions referenced only from vtables or other data are not found by code analysis.
- **Fix:** scan data for pointers into code and add them to the function list, but review the list: adding
  every scan hit split a real function and caused a 2.1 GB allocation at boot. Keep a curated list per game.
- **Check:** log every unmapped indirect call target with its caller.

---

## Audio (XMA)

### A packet tail shorter than a frame length is padding

- **Game:** SCB
- **Symptom:** bursts of decoder errors and garbled audio (290 errors on one test route, 0 after the fix).
- **Cause:** when fewer than 15 bits remain before a packet end and the next packet's first-frame offset is
  0, the bits are padding. Reading a 15-bit frame length across the packet header gives a garbage length
  and desyncs the stream.
- **Fix:** treat those trailing bits as padding and continue at the next packet's first frame.
- **Check:** count decoder errors on a long route.

### Hardware loops

- **Game:** SCDA
- **Symptom:** looped sound effects and music stop after one pass (surround channels silent after ~50 s).
- **Cause:** XAudio voices use loop count 255 with loop start/end bit offsets inside one input buffer; the
  decoder ignored them. A first fix that looped per packet with a fresh decoder added ~512 samples of
  silence at every loop.
- **Fix:** decode per frame. Loop start and end are frame bit offsets; the loop end frame plays subframes
  0..subEnd, loop start drops skip x 128 samples, decoder state carries across the jump. In these games the
  loop subframe end was dword1 bits 12-13, not 14-16: read from the title's XAudio code and confirmed by
  measuring the music's loop period. Upstream Xenia labels bits 12-13 `loop_subframe_start` and 14-16
  `loop_subframe_end`, so check this against your own title.
- **Check:** measure the music loop period (autocorrelation) against the loop fields.

### Frames split across buffers

- **Game:** SCC
- **Symptom:** streamed music and cutscene sound stop within seconds.
- **Cause:** a frame split across a packet boundary into a buffer not yet valid kept the current buffer.
  The title only refills after the buffer is released, so the stream deadlocked.
- **Fix:** carry the split part and release the buffer, as Xenia's XMA context does.
- **Check:** play a streamed track for several minutes.

### More than one render client

- **Game:** SCC, Blacklist 360 (also seen in Double Agent's log: two clients)
- **Symptom:** Blacklist: no sound in Bink videos (the intro) and cutscenes, game sound fine. The first
  engine (Bink's) starves once the second (the Dare sound engine) registers.
- **Cause:** the title registers two XAudio render driver clients; keeping only the last one drops the
  other's audio.
- **Fix:** give each client its own driver handle, pump every client each 256-sample tick and sum their
  frames before output.
- **Check:** `grep "\[audio\] client" game.log` shows more than one; dump the output (SCDA_DUMP_AUDIO) over
  a video and measure the level.

---

## GPU (Xenos)

### Single-level depth fetches smaller than the resolve

- **Game:** SCB
- **Symptom:** a bright 16-pixel strip on the right edge of the screen.
- **Cause:** a depth-restore pass fetches 1200x720 from a pitch-aligned 1216x720 depth resolve. Binding the
  whole texture stretched depth by 1216/1200, and the last columns read texels that were never written.
- **Fix:** crop the bound view to the size in the fetch constant when it is smaller than the resolve.
- **Check:** look at the right edge of any screen that restores depth.

### Single-level depth fetches must not see the Hi-Z mips

- **Game:** SCB
- **Symptom:** a horizon band drawn over near geometry.
- **Cause:** with a Hi-Z depth pyramid (max mips) stored on the same texture, a single-level `k_24_8` fetch
  sampled the max mips.
- **Fix:** bind pyramid level 0 only for single-level depth fetches.

### tfetch3D on a 2D texture

- **Game:** SCDA
- **Symptom:** black screen in some levels (bloom/glow path).
- **Cause:** shaders use `tfetch3D` on textures that are 2D; the translator bound an empty 3D slot.
- **Fix:** mark fetch constants that are plain 2D textures and sample the 2D binding for them. `tfetch3D`
  also reads stacked (array) textures: keep those on a binding that preserves the layer.

### Pixel shaders that write depth

- **Game:** SCB
- **Symptom:** horizon band over near geometry; wrong lighting depth.
- **Cause:** the translator ignored `oDepth`.
- **Fix:** export `oDepth` as `SV_Depth` for shaders that write it.

### Display gamma type must be sRGB for a PC monitor

- **Game:** SCB
- **Symptom:** every map too dark, shadows crushed to black (mean luma about half of what it should be).
- **Cause:** the `VdGetCurrentDisplayGamma` stub reported type 2 (BT.709, a TV). The title builds its display
  gamma ramp from that type: it wrote an sRGB to BT.709 conversion (input 128 to 0.45, 16 to 0.023). A TV
  decodes that signal back; a PC monitor shows it as sRGB, too dark.
- **Fix:** report type 1 (sRGB), as Xenia does by default. Measured: SCB mission 1 mean luma 12 to 24.
- **Check:** trace the ramp writes (`DC_LUT` index 0x1922 and entry 0x1925); with an sRGB display they
  should be close to identity.

### GPU-only resolves read by the CPU through the physical view

- **Game:** TTT2
- **Symptom:** a picture the title builds on the CPU from a render result is black (TTT2: the custom
  character card, a DXT1 thumbnail compressed from a 128x304 resolve).
- **Cause:** a host GPU backend keeps resolves on the GPU and writes them back to guest memory only when the CPU
  reads them through the cached `0xC0000000` view. This read went through the uncached `0xA0000000` view, which
  was never written: every byte was zero.
- **Fix:** mark a GPU-only resolve's A-view pages `PAGE_GUARD`. The first CPU touch faults; the handler writes
  the resolve back and the access retries, so only resolves the CPU really reads are copied. Guard only pages
  not already flagged (a per-frame resolve the CPU never reads then costs nothing). `ReadFile` and
  `ReadProcessMemory` into guest memory fail on a guard page instead of faulting: make that range coherent
  first. Freeing physical memory drops its guards. Keep the handler's re-arm state per thread as a stack,
  since a writeback inside the handler can fault again.
- **Check:** trace every resolve and writeback with its cause; the thumbnail's bytes must not be all zero.

### Windows write watch calls a page written on its first read

- **Game:** TTT2
- **Symptom:** the guard fix above fires, but the writeback is skipped as "the CPU wrote this since the
  resolve", and the result stays black.
- **Cause:** `MEM_WRITE_WATCH` reports a never-touched page as written on its first access of any kind, a read
  included (checked with a standalone program: a first read of a fresh page reports it written, a second does
  not). GPU-only resolve pages are never touched by the CPU, so the first read marks them written.
- **Fix:** trust the guard fault over write watch. Every CPU write to a guarded page faults first, and the
  OS's own writes fail on a guard page, so a writeback started by a guard fault ignores write watch.
- **Check:** with a resolve trace on, a skipped writeback should list the pages "written" after the resolve;
  if the only one is the faulting page, this is it.

### Intel GPUs drop draws below the render target's height

- **Game:** TTT2
- **Symptom:** on Intel integrated graphics (HD/UHD 620/630, Ice Lake UHD) the bottom part of the screen is
  missing or corrupt; AMD and NVIDIA are fine.
- **Cause:** the draw viewport is the Xenos surface height (2048 rows) while the host render targets hold only
  the rows in use (768 in a fight). Intel drivers drop or corrupt everything below 768/2048 = 37.5% of the
  viewport.
- **Fix:** on Intel GPUs size render targets to the whole viewport (or clamp the viewport to the target).
  Keep a switch to force it on or off for other GPUs.
- **Check:** test on one Intel iGPU before release.

---

## Discs

### Multi-disc games: merge the file tables

- **Game:** SCB (UE3)
- **Symptom:** every disc 2 map fails to load (null file reader).
- **Cause:** UE3 360 games keep a file table (`_dvd.layout`) per disc. Merging the two discs' files into
  one folder but keeping disc 1's table hid every disc 2 file.
- **Fix:** merge both discs' layout tables when merging the discs. Also: disc 2 with its title update can
  give the same executable as disc 1, so one lift may cover both (check the hash).
- **Check:** load one map from each disc.

### Each disc's xex pairs with only some title update files
- **Symptom:** the patched image hash does not match even though the title update is right, or the install
  works but `default.xexhdr` differs from the tested build.
- **Cause:** a multi-disc title ships a different build of `default.xex` on each disc, and the title update
  carries one delta per disc (`discNNN/default.xexp`). Not every TU file (each media ID) patches every disc's xex.
  The header written next to the image comes from whichever disc built it.
- **Fix:** try disc 1's xex with the disc001 patch first, then disc 2 with disc002, and accept only the image
  with the expected hash. Keep the same disc order as the build the recompiler was made from.
- **Check:** hash the image and compare `default.xexhdr` byte for byte with the reference install (Blacklist:
  TU3 tu00000005/04 patch disc 1; all four TU3 files patch disc 2; the two headers differ by 311 bytes).

### A native installer/launcher instead of HTML
- **Symptom:** a launcher design arrives as an HTML page; WebView2 would add a runtime dependency and a
  browser-shaped app.
- **Fix:** Win32 borderless window (WS_POPUP|WS_THICKFRAME, WM_NCCALCSIZE returning 0, WM_NCHITTEST for edges
  and the header) + D3D11 + Dear ImGui draws the same design in one exe; the game exe and tools go in as RCDATA.
- **Check:** without screen capture, add an env test mode that renders hidden and saves its own back buffer
  (Blacklist: `BL_LAUNCHER_SHOT`), at several window sizes, to catch overlaps.

### Content packages on the disc need the game's install step

- **Game:** SCB (UE3)
- **Symptom:** the HD texture pack on disc 2 (an STFS content package) is found and registered, but the
  game keeps loading its standard textures.
- **Cause:** the file manager sends texture streams to the package only after an "install" command mounts
  it (here as `HDD_INSTALL`). On a console the disc 2 or install flow queues that command. With merged discs
  nothing ever does, and no code calls the method that queues it.
- **Fix:** extract the package, let the game's own probe find it, then have the runtime call the method that
  queues the command, once, after sign-in (an earlier call fails the per-user check). Only when a package
  is present.
- **Check:** log the file manager's package root after boot, and compare one frame with and without.

### Test runs read the user's real settings file

- **Game:** SCB (any runtime that finds its settings with `SHGetKnownFolderPath`)
- **Symptom:** a test run started with `LOCALAPPDATA` pointing at a scratch folder ignores the `settings.ini` put
  there. The option being tested stays at the user's own value, and a test run can overwrite the user's file.
- **Cause:** `SHGetKnownFolderPath(FOLDERID_LocalAppData)` reads the user profile, not the `LOCALAPPDATA`
  environment variable. Save and content paths built from the environment variable do move; settings do not.
- **Fix:** give the runtime an explicit override (`SCDA_SETTINGS=<file>`) and set it in every scripted run.
- **Check:** log the option's value at startup in the test run.

### Button prompt icons: find them by the hash of their DDS data
- **Symptom:** the prompt swap (PlayStation/keyboard icons) never fires in a new game; its icon table holds the
  previous game's hashes.
- **Cause:** the table is per game. UI icons are often stored as plain PC-style DDS files inside the game's UI
  package (Blacklist: zlib streams in `Default/dynamicflash.umd`), and the game tiles them at load.
- **Fix:** inflate the package, scan for `DDS |` headers, hash each level 0 with the renderer's block hash
  (untiled, endian-swapped = DDS order, so FNV over the DDS bytes matches), decode them into a contact sheet and
  name the button icons by eye. Many games also ship the other platform's icons in the same package (Blacklist
  has the PS3 set): map each Xbox icon to its twin and load those at run time from the player's files.
- **Check:** `SCDA_TRACE_PROMPTS=1` logs each icon the renderer recognises; test runs need their own settings
  file (`SCDA_SETTINGS`), because the settings path comes from the known folder, not the LOCALAPPDATA variable.

### Hooks copied from another game's runtime are silently dead
- **Symptom:** a setting ported with a forked runtime (FOV slider) does nothing, with no error in the log.
- **Cause:** the hook overrides `sub_<address>` and reads globals at fixed addresses from the first game. In the
  new game those addresses are other functions (or never called), so the hook never fires or finds nothing.
- **Fix:** re-find every hooked function and global in the new game (trace the math helper the feature uses,
  e.g. tan of FOV/2, then its caller), and turn the old hooks into no-ops.
- **Check:** after forking, list every `PPC_FUNC(sub_...)` override and every hard-coded guest address; prove
  each one fires in the new game with a trace before trusting the feature.

### Frame queue cap counting partial frames
- **Symptom:** at a higher frame rate (vblank doubled for 60 fps), one heavy scene shows ~3 frames per second
  while the guest still swaps ~50 times per second; thousands of dropped frames, render ms per frame looks huge.
- **Cause:** the renderer queue caps finished Frames at N, but a guest frame is handed over in pieces each time the
  title waits on the GPU (partial Frames). A title that waits ~70 times per frame overflows the cap with one
  frame's pieces, so whole guest frames are dropped. Dropped frames answer their queries with the fallback, the
  title runs further ahead, and it splits even more: a spiral.
- **Fix:** cap distinct guest frames (partials of one frame are adjacent in the queue), not queue entries.
- **Check:** log totals of partials and drops next to each `[frame]` line; drops should stay 0 when the renderer
  keeps up (Blacklist prologue at 60: 15000 drops -> 0).

---

## Linux and other non-Windows hosts

Most recomp runtimes start on Windows and reach Linux through a Win32 layer (DXVK Native and a shim). These broke
TTT2's Linux build after the Windows build was working.

### Guest 32-bit lock words declared as `long`

- **Game:** TTT2
- **Symptom:** the game hangs on its first frame on Linux, in the GPU interrupt path.
- **Cause:** 32-bit guest lock words were `volatile long`. `long` is 32 bits on Windows and 64 bits on Linux, so
  each access read and wrote 8 bytes of guest memory instead of 4.
- **Fix:** use `int32_t` (or a `LONG` that is 32 bits on both) for every word that lives in guest memory.
- **Check:** `static_assert(sizeof(x) == 4)` on each guest lock word type.

### Generated code needs clang-cl's defaults on other compilers

- **Game:** TTT2
- **Symptom:** the Linux build of the same generated sources is not the same code as the Windows build; bugs
  that show up on one platform only.
- **Cause:** clang-cl compiles with `-fno-strict-aliasing` and `-fms-volatile` by default; plain clang on Linux
  does not. Generated PPC code reads the same memory through different types and uses `volatile` for guest
  memory ordering, so both flags change what it does.
- **Fix:** build the generated code with `-fno-strict-aliasing -fms-volatile` on every non-MSVC target.
- **Check:** compare the compile flags of the generated-code targets on each platform.

### Write watch emulated with mprotect

- **Game:** TTT2
- **Symptom:** missed GPU texture updates, a fault loop, or `EFAULT` from file reads on Linux.
- **Cause:** write watch is done by keeping pages read-only and recording the first write from `SIGSEGV`.
  - Clearing the written bit before re-protecting a page lets a write in between pass unrecorded.
  - `mprotect` can fail once the process runs out of mappings (`vm.max_map_count`); retrying loops on the same
    fault.
  - `read(2)` straight into a protected guest page fails with `EFAULT` instead of faulting.
- **Fix:** re-protect, then clear the bit, both under the lock. On an `mprotect` failure, turn write watch off
  and make `GetWriteWatch` fail (callers take that as "all written"). Read files into a host buffer and copy.
- **Check:** a stress test with several threads writing while another resets the watch.

### Standard handles sign-extended in the Win32 shim

- **Game:** TTT2
- **Symptom:** a start without arguments crashes on Linux when something writes to standard error.
- **Cause:** `GetStdHandle` sign-extends `(DWORD)-12` to a 64-bit `HANDLE`, while `GetFileType` / `WriteFile`
  in the shim compared against the zero-extended value, so standard error was taken for a file object.
- **Fix:** treat pseudo-handles as their own kind, never as objects; take a standard handle's path from
  `/proc/self/fd`.
- **Check:** start the game with no arguments and with standard error closed.
