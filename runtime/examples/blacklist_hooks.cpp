// Example: how Blacklist 360 wires itself to this library (built and linked against it at Blacklist commit 6069daf).
// Its own headers (settings.h, prompts.h, gpu/frame_queue.h) are not part of this repo.
// Blacklist 360's side of Xbox360-Recomp-Runtime: XrConfig values and hooks, the title's own XAPI
// SwitchToFiber, and the Gear allocator attribution (guest addresses: default.xex TU3).
#include <windows.h>
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <vector>
#include <xr/config.h>
#include <xr/fibers.h>
#include <xr/runtime.h>
#include <gpu/frame_queue.h>
#include <pad.h>
#include <prompts.h>
#include <settings.h>

// Who asks the Gear pool for memory: for each page request of the Gear page provider (sub_824CCC40 through XAPI
// VirtualAlloc), walk the guest back chain ([frame] = caller frame, return address at caller frame - 8) and key
// the bytes by the first two return addresses outside Gear (0x824C0000-0x824E0000) and XAPI (0x834E0000-0x834F0000).
// Logged at 300 MB, 600 MB and on demand (GearAttributionDump, first out-of-memory). SCDA_NO_GEAR_STACKS=1: off.
#include <array>
#include <map>
#include <mutex>
namespace
{
std::mutex g_gearMutex;
std::map<std::array<uint32_t, 5>, std::pair<uint64_t, uint32_t>> g_gearBy; // first 5 return addresses -> (bytes, count)
uint64_t g_gearTotal = 0;
}

void GearAttributionDump(const char* why)
{
    std::lock_guard lock(g_gearMutex);
    std::vector<std::pair<std::array<uint32_t, 5>, std::pair<uint64_t, uint32_t>>> v(g_gearBy.begin(), g_gearBy.end());
    std::sort(v.begin(), v.end(), [](auto& a, auto& b) { return a.second.first > b.second.first; });
    RuntimeLog("[gear] %s: %llu MB requested through the Gear page provider, top callers:\n", why, (unsigned long long)(g_gearTotal >> 20));
    for (size_t i = 0; i < v.size() && i < 15; i++)
        RuntimeLog("[gear]   %08X <- %08X <- %08X <- %08X <- %08X: %llu MB in %u requests\n", v[i].first[0], v[i].first[1],
            v[i].first[2], v[i].first[3], v[i].first[4], (unsigned long long)(v[i].second.first >> 20), v[i].second.second);
}

static void GearAttribute(uint32_t r1, uint32_t size)
{
    static const bool off = getenv("SCDA_NO_GEAR_STACKS") != nullptr;
    if (off)
        return;
    std::array<uint32_t, 5> found{};
    uint32_t n = 0, f = r1;
    for (int depth = 0; depth < 32 && n < 5; depth++)
    {
        if (f < 0x10000000 || f >= 0x80000000)
            break;
        const uint32_t prev = GuestLoad32(f);
        if (prev <= f || prev >= 0x80000000)
            break;
        const uint32_t ret = GuestLoad32(prev - 8);
        const bool gear = ret >= 0x824C0000 && ret < 0x824E0000, xapi = ret >= 0x834E0000 && ret < 0x834F0000;
        if (ret >= 0x82000000 && ret < 0x84200000 && !gear && !xapi)
            found[n++] = ret;
        f = prev;
    }
    std::lock_guard lock(g_gearMutex);
    auto& e = g_gearBy[found];
    e.first += size;
    e.second++;
    const uint64_t before = g_gearTotal;
    g_gearTotal += size;
    for (uint64_t mark : { 300ull << 20, 600ull << 20 })
        if (before < mark && g_gearTotal >= mark)
        {
            g_gearMutex.unlock();
            GearAttributionDump(mark == (300ull << 20) ? "300 MB" : "600 MB");
            g_gearMutex.lock();
        }
}


// Screens\<lang>\Continue.bmp bakes in the Xbox A button: for other prompt styles, open a copy
// redrawn by PromptPatchContinueBmp (next to settings.ini, prompts\Continue_<lang>_<style>.bmp).
static std::string PromptScreenPath(const std::string& host)
{
    const size_t slash = host.find_last_of('\\');
    const PromptStyle style = CurrentPromptStyle();
    if (style == PromptStyle::Xbox || slash == std::string::npos || slash == 0 || _stricmp(host.c_str() + slash + 1, "continue.bmp") != 0)
        return host;
    const size_t langSlash = host.find_last_of('\\', slash - 1);
    const std::string lang = langSlash == std::string::npos ? "x" : host.substr(langSlash + 1, slash - langSlash - 1);
    const std::filesystem::path dir = SettingsPath().parent_path() / "prompts";
    const std::filesystem::path out = dir / ("Continue_" + lang + "_" + std::to_string(int(style)) + ".bmp");
    std::vector<uint8_t> bytes;
    {
        std::ifstream in(host, std::ios::binary);
        bytes.assign(std::istreambuf_iterator<char>(in), {});
    }
    if (!PromptPatchContinueBmp(bytes, style))
        return host;
    std::error_code ec;
    std::filesystem::create_directories(dir, ec);
    std::ofstream o(out, std::ios::binary | std::ios::trunc);
    o.write(reinterpret_cast<const char*>(bytes.data()), std::streamsize(bytes.size()));
    o.close();
    if (!o.good())
        return host;
    RuntimeLog("[prompts] %s -> %s\n", host.c_str(), out.string().c_str());
    return out.string();
}


// XAPI SwitchToFiber (TU3 image), replaced by the runtime's host-fiber version.
extern "C" PPC_FUNC(__imp__sub_834ED760);
PPC_FUNC(sub_834ED760) { XrSwitchToFiber(ctx, base); }

// XAPI DeleteFiber (TU3 image): the runtime forgets the host fiber first.
extern "C" PPC_FUNC(__imp__sub_834E44A0);
PPC_FUNC(sub_834E44A0)
{
    XrDeleteFiber(ctx);
    __imp__sub_834E44A0(ctx, base);
}

// The caller of XAPI VirtualAlloc/VirtualFree (sub_834E3F00, frame 96): its caller's lr at r1+88.
static uint32_t BlAllocTag(const PPCContext& ctx)
{
    return uint32_t(ctx.lr) == 0x834E3F24 ? GuestLoad32(ctx.r1.u32 + 88) : uint32_t(ctx.lr);
}

static void BlOnVirtualAlloc(const PPCContext& ctx, uint32_t want, uint32_t, uint32_t size)
{
    if (!want && uint32_t(ctx.lr) == 0x834E3F24 && GuestLoad32(ctx.r1.u32 + 88) == 0x824CCC8C)
        GearAttribute(ctx.r1.u32, size);
}

void BlConfigure()
{
    XrTitleConfig& c = XrConfig();
    c.imageSize = 0x2160000;
    c.entryPoint = 0x834DE088;
    c.imageSha256 = SCDA_EXPECTED_IMAGE_SHA256;
    c.language = GameLanguage();
    const InputSettings input = LoadInputSettings(SettingsPath());
    c.sdlGamepads = input.sdlGamepads;
    c.mouseLook = input.mouseLook;
    c.mouseSensitivity = input.mouseSensitivity;
    c.mouseInvertY = input.mouseInvertY;
    c.allocTag = BlAllocTag;
    c.onVirtualAlloc = BlOnVirtualAlloc;
    c.onOutOfMemory = GearAttributionDump;
    c.rewriteHostPath = PromptScreenPath;
    c.frameCount = [] { return uint64_t(Frames().FramesEnded()); };
    c.onInputDevice = [](int kind, bool pad, bool keyboard) { PromptNoteInput(PadKind(kind), pad, keyboard); };
}
