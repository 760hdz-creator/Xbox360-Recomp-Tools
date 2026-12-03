// Per-title configuration: the only place a game tells the runtime about itself.
// Fill XrConfig() before the first guest thread starts (main, before LoadFlatImage). Every hook is optional:
// nullptr keeps the runtime's default behaviour.
#pragma once
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <string>

struct PPCContext;

struct XrTitleConfig
{
    // ---- The executable (tools/xex_dump output; generated/ppc_config.h has the size) ----
    uint32_t imageBase = 0x82000000;
    uint32_t imageSize = 0;            // PPC_IMAGE_SIZE
    uint32_t entryPoint = 0;           // XEX entry point (LDR_DATA_TABLE_ENTRY EntryPoint)
    std::string imageSha256;           // expected SHA-256 of the flat image (hex); empty = not checked

    // ---- Console settings the title asks for ----
    uint16_t xdkBuild = 9328;          // XboxKrnlVersion build (the XDK the title links)
    uint32_t language = 1;             // X_LANGUAGE (1 English): XGetLanguage, XCONFIG_USER_LANGUAGE
    bool sdlGamepads = true;           // SDL3 pads (PlayStation, Switch) when no XInput pad is connected
    bool mouseLook = true;             // raw mouse motion drives the right stick while the window has focus
    float mouseSensitivity = 1.0f;
    bool mouseInvertY = false;

    // ---- Hooks ----
    // NtAllocateVirtualMemory: tag for the allocation report (default: the caller's lr). A title whose
    // allocations all pass through one XAPI wrapper can return the wrapper's caller instead.
    uint32_t (*allocTag)(const PPCContext& ctx) = nullptr;
    // Called after every successful NtAllocateVirtualMemory (title allocators' page attribution).
    void (*onVirtualAlloc)(const PPCContext& ctx, uint32_t want, uint32_t address, uint32_t size) = nullptr;
    // Called once on the first guest out-of-memory, after the runtime's own report.
    void (*onOutOfMemory)(const char* why) = nullptr;
    // File open: may replace the host path the guest path resolved to (e.g. patched UI images).
    // Return the path unchanged to keep it.
    std::string (*rewriteHostPath)(const std::string& hostPath) = nullptr;
    // Guest frames presented so far (input scripts and logs count frames with it). Default: 0.
    uint64_t (*frameCount)() = nullptr;
    // True while the game window has focus (keyboard and mouse only reach the title then). Default: the
    // foreground window belongs to this process.
    bool (*windowFocused)() = nullptr;
    // Every input poll: the connected pad's PadKind (pad.h: 0 none, 1 Xbox, 2 PS4, 3 PS5) and whether the pad or
    // the keyboard/mouse is in use. For button prompts.
    void (*onInputDevice)(int kind, bool padActive, bool keyboardActive) = nullptr;
};

XrTitleConfig& XrConfig();

// Host folders, set by the game's main before the title starts:
//   g_contentDir  XContent saves and DLC (<dir>\<type 8-hex>\<name>)
//   g_profileDir  profile settings blobs; ends with a backslash
extern std::string g_contentDir, g_profileDir;

// Environment switches: XR_<name>, else the older SCDA_<name> (ports that started from the SCDA runtime).
// Returns nullptr when neither is set.
const char* XrEnv(const char* name);

// Data imports (kernel variables the title reads, e.g. XboxKrnlVersion, KeTimeStampBundle): each record gets a
// filled block. The game builds the list from its generated import_vars.inc:
//   #define X(lib, ordinal, name, va) { #name, va },
//   static const XrDataImport kImports[] = {
//   #include "import_vars.inc"
//   };
//   XrInitDataImports(kImports, std::size(kImports));  // after LoadFlatImage, before the title starts
struct XrDataImport
{
    const char* name;
    uint32_t recordVa;
};
void XrInitDataImports(const XrDataImport* list, size_t count);
