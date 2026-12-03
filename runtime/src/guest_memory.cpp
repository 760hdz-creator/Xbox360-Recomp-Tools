// Guest memory: the 4 GB guest address space (physical memory mirrored at 0xA0000000 and 0xC0000000), the
// function table, the guest heaps with allocation tags, and the runtime log.
#include <windows.h>
#include <cstdarg>
#include <cstdlib>
#include <cstring>
#include <algorithm>
#include <mutex>
#include <unordered_map>
#include <string>
#include <vector>
#include <xr/alloc_tracker.h>
#include <xr/guest_heap.h>
#include <xr/input.h>
#include <xr/memory.h>
#include <xr/runtime.h>

uint8_t* g_base;

static FILE* g_log;

void RuntimeLogOpen(const char* path)
{
    if (g_log)
        fclose(g_log);
    g_log = path ? fopen(path, "w") : nullptr;
}

void RuntimeLog(const char* fmt, ...)
{
    static std::mutex m;
    va_list args;
    // A route waiting on a log line (SCDA_AUTOPRESS "wait:log:"): format once and match after the write.
    if (RouteActive())
    {
        char line[1024];
        va_start(args, fmt);
        vsnprintf(line, sizeof(line), fmt, args);
        va_end(args);
        {
            std::lock_guard lock(m);
            fputs(line, stderr);
            if (g_log)
            {
                fputs(line, g_log);
                fflush(g_log);
            }
        }
        RouteFeedLog(line, XrConfig().frameCount ? XrConfig().frameCount() : 0);
        return;
    }
    std::lock_guard lock(m);
    va_start(args, fmt);
    vfprintf(stderr, fmt, args);
    va_end(args);
    if (g_log)
    {
        va_start(args, fmt);
        vfprintf(g_log, fmt, args);
        va_end(args);
        fflush(g_log);
    }
}

static thread_local uint32_t t_allocTag;
static std::mutex g_tagMutex;
static std::unordered_map<uint32_t, std::pair<uint32_t, uint32_t>> g_tags; // virtual base -> (tag, size)
static std::unordered_map<uint32_t, std::pair<uint64_t, uint64_t>> g_tagTotals; // tag -> (allocated, freed) bytes
void GuestAllocTag(uint32_t tag) { t_allocTag = tag; }

// The 3 tags with the most live bytes: "tag live/allocated/freed MB" (the 20 s [mem] line).
std::string GuestAllocTagReport()
{
    std::lock_guard lock(g_tagMutex);
    std::vector<std::pair<uint32_t, std::pair<uint64_t, uint64_t>>> v(g_tagTotals.begin(), g_tagTotals.end());
    std::sort(v.begin(), v.end(), [](auto& a, auto& b) { return a.second.first - a.second.second > b.second.first - b.second.second; });
    std::string out;
    char buf[96];
    for (size_t i = 0; i < v.size() && i < 3; i++)
    {
        snprintf(buf, sizeof(buf), " %08X %llu/%llu/%llu", v[i].first, (unsigned long long)((v[i].second.first - v[i].second.second) >> 20),
            (unsigned long long)(v[i].second.first >> 20), (unsigned long long)(v[i].second.second >> 20));
        out += buf;
    }
    return out;
}

// Live virtual-heap blocks by tag, biggest first (first out-of-memory only).
static void DumpAllocTags()
{
    std::unordered_map<uint32_t, std::pair<uint64_t, uint32_t>> byTag; // tag -> (bytes, count)
    {
        std::lock_guard lock(g_tagMutex);
        for (auto& [b, ts] : g_tags)
        {
            auto& e = byTag[ts.first];
            e.first += ts.second;
            e.second++;
        }
    }
    std::vector<std::pair<uint32_t, std::pair<uint64_t, uint32_t>>> v(byTag.begin(), byTag.end());
    std::sort(v.begin(), v.end(), [](auto& a, auto& b) { return a.second.first > b.second.first; });
    for (size_t i = 0; i < v.size() && i < 30; i++)
        RuntimeLog("[mem]   tag %08X: %llu KB in %u blocks\n", v[i].first, (unsigned long long)(v[i].second.first >> 10), v[i].second.second);
}

static uint32_t TitleHeapAlloc(GuestHeap& heap, uint32_t size, uint32_t align, bool quiet = false)
{
    if (align < 16)
        align = 16;
    // Zero-size requests still take space: two allocations never share a base.
    uint32_t addr = heap.Alloc(size ? size : 16, align);
    if (!addr && quiet)
        return 0;
    if (!addr)
    {
        uint64_t total = 0, largest = 0;
        heap.FreeStats(total, largest);
        static int n = 0;
        if (n++ < 20 || (n & 1023) == 0)
            RuntimeLog("[mem] out of guest memory (size 0x%X) in heap 0x%08X: %llu KB free, largest block %llu KB (#%d)\n",
                size, heap.Lo(), (unsigned long long)(total >> 10), (unsigned long long)(largest >> 10), n);
        if (n == 1 && (heap.Lo() == 0x40000000 || heap.Lo() == 0x10000000))
        {
            DumpAllocTags();
            if (XrConfig().onOutOfMemory)
                XrConfig().onOutOfMemory("out of memory");
        }
        return 0;
    }
    memset(g_base + addr, 0, size);
    GuestAllocations().Add(addr, size);
    if (heap.Lo() == 0x40000000 || heap.Lo() == 0x10000000)
    {
        std::lock_guard lock(g_tagMutex);
        g_tags[addr] = { t_allocTag, size };
        g_tagTotals[t_allocTag].first += size;
    }
    return addr;
}

static GuestHeap g_virtualHeap(0x40000000, 0x7F000000);
// 4 KB-page title allocations (NtAllocateVirtualMemory without MEM_LARGE_PAGES), as Xenia's v00000000 heap: the
// title then has two virtual regions like on the console. With one 1 GB heap, Blacklist's engine allocator ran
// it out. Starts at 256 MB so small bogus pointers still fault.
static GuestHeap g_virtualLowHeap(0x10000000, 0x40000000);
static GuestHeap g_physicalHeap(0xA0000000, 0xC0000000);
// Stops below the GPU register block at 0x7FC80000 (kGpuRegBase).
static GuestHeap g_serviceHeap(0x7F000000, 0x7FC00000);

// When the main heap is full, the low heap takes the request (a title holding more than one region, as
// Blacklist's engine allocator did before NtQueryVirtualMemory was real). XR_NO_HEAP_FALLBACK=1: off.
uint32_t GuestAllocVirtual(uint32_t size, uint32_t align)
{
    static const bool noFallback = XrEnv("NO_HEAP_FALLBACK") != nullptr;
    if (!noFallback)
        if (const uint32_t a = TitleHeapAlloc(g_virtualHeap, size, align, true))
            return a;
        else if (const uint32_t b = TitleHeapAlloc(g_virtualLowHeap, size, align, true))
        {
            static int n = 0;
            if (n++ < 3)
                RuntimeLog("[mem] main heap full: 0x%X from the low heap (fallback #%d)\n", size, n);
            return b;
        }
    return TitleHeapAlloc(g_virtualHeap, size, align);
}
uint32_t GuestAllocVirtualLow(uint32_t size, uint32_t align)
{
    const uint32_t a = TitleHeapAlloc(g_virtualLowHeap, size, align);
    return a ? a : TitleHeapAlloc(g_virtualHeap, size, align); // full: the main heap
}
uint32_t GuestAllocPhysical(uint32_t size, uint32_t align) { return TitleHeapAlloc(g_physicalHeap, size, align); }
uint32_t GuestAllocService(uint32_t size, uint32_t align) { return TitleHeapAlloc(g_serviceHeap, size, align); }
void GuestFreeVirtual(uint32_t base, uint32_t size)
{
    (base < 0x40000000 ? g_virtualLowHeap : g_virtualHeap).Free(base, size ? size : 16);
    std::lock_guard lock(g_tagMutex);
    if (auto it = g_tags.find(base); it != g_tags.end())
    {
        g_tagTotals[it->second.first].second += it->second.second;
        g_tags.erase(it);
    }
}
void GuestFreePhysical(uint32_t base, uint32_t size) { g_physicalHeap.Free(base, size ? size : 16); }
uint32_t GuestTitleAllocatedBytes()
{
    return uint32_t(GuestAllocations().BytesIn(0x10000000, 0x7F000000) + GuestAllocations().BytesIn(0xA0000000, 0xC0000000));
}

// Every function-table slot without a recompiled function lands here.
static PPC_FUNC(UnmappedCall)
{
    RuntimeLog("[fatal] indirect call to unmapped guest address ctr=0x%08X lr=0x%08X\n", ctx.ctr.u32, uint32_t(ctx.lr));
    std::_Exit(3);
}

// Physical memory (512 MB) appears twice in guest space: 0xA0000000 (64 KB pages, where the
// physical allocator hands it out) and 0xC0000000 (16 MB pages; D3D reads shader microcode
// there). Both are views of one pagefile section; the rest of the 4 GB is plain memory.
// shortcut: the 0xE0000000 (4 KB page) alias is not mirrored yet; SCDA_TRAP_ALIAS=1 traps it.
static constexpr uint64_t kPhysicalViews[] = { 0xA0000000ull, 0xC0000000ull };
static constexpr uint64_t kPhysicalSize = 0x20000000ull;

static uint8_t* ReserveMirroredMemory(uint8_t* want)
{
    using VirtualAlloc2Fn = PVOID(WINAPI*)(HANDLE, PVOID, SIZE_T, ULONG, ULONG, MEM_EXTENDED_PARAMETER*, ULONG);
    using MapViewOfFile3Fn = PVOID(WINAPI*)(HANDLE, HANDLE, PVOID, ULONG64, SIZE_T, ULONG, ULONG, MEM_EXTENDED_PARAMETER*, ULONG);
    HMODULE kb = GetModuleHandleW(L"kernelbase.dll");
    auto alloc2 = kb ? (VirtualAlloc2Fn)GetProcAddress(kb, "VirtualAlloc2") : nullptr;
    auto map3 = kb ? (MapViewOfFile3Fn)GetProcAddress(kb, "MapViewOfFile3") : nullptr;
    if (!alloc2 || !map3)
        return nullptr;
    HANDLE section = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, DWORD(kPhysicalSize), nullptr);
    if (!section)
        return nullptr;
    auto* base = (uint8_t*)alloc2(nullptr, want, PPC_MEMORY_SIZE, MEM_RESERVE | MEM_RESERVE_PLACEHOLDER, PAGE_NOACCESS, nullptr, 0);
    if (!base)
    {
        CloseHandle(section);
        return nullptr;
    }
    // Split the placeholder at the view boundaries, then fill each piece.
    for (uint64_t view : kPhysicalViews)
        VirtualFree(base + view, kPhysicalSize, MEM_RELEASE | MEM_PRESERVE_PLACEHOLDER);
    bool ok = true;
    for (uint64_t view : kPhysicalViews)
        ok &= map3(section, GetCurrentProcess(), base + view, 0, kPhysicalSize, MEM_REPLACE_PLACEHOLDER, PAGE_READWRITE, nullptr, 0) != nullptr;
    // Plain memory below the first view and above the last (views are contiguous).
    uint64_t lo = kPhysicalViews[0], hi = kPhysicalViews[std::size(kPhysicalViews) - 1] + kPhysicalSize;
    ok &= alloc2(nullptr, base, lo, MEM_RESERVE | MEM_COMMIT | MEM_REPLACE_PLACEHOLDER, PAGE_READWRITE, nullptr, 0) != nullptr;
    ok &= alloc2(nullptr, base + hi, PPC_MEMORY_SIZE - hi, MEM_RESERVE | MEM_COMMIT | MEM_REPLACE_PLACEHOLDER, PAGE_READWRITE, nullptr, 0) != nullptr;
    CloseHandle(section); // the views keep it alive
    if (!ok)
        RuntimeLog("[mem] mirrored physical memory setup failed\n");
    return ok ? base : nullptr; // shortcut: a failed setup leaks its reservation; the process exits anyway
}

bool XrInitGuestMemory()
{
    // Prefer 0x100000000 like UnleashedRecomp so host pointers never alias low guest addresses.
    g_base = ReserveMirroredMemory((uint8_t*)0x100000000ull);
    if (!g_base)
        g_base = ReserveMirroredMemory(nullptr);
    if (!g_base)
        return false;

    // Null guest page traps.
    DWORD old;
    VirtualProtect(g_base, 4096, PAGE_NOACCESS, &old);
    if (XrEnv("TRAP_ALIAS"))
        VirtualProtect(g_base + 0xE0000000ull, 0x20000000, PAGE_NOACCESS, &old);

    for (uint64_t guest = PPC_CODE_BASE; guest < PPC_CODE_BASE + PPC_CODE_SIZE; guest += 4)
        PPC_LOOKUP_FUNC(g_base, guest) = UnmappedCall;
    size_t count = 0;
    for (size_t i = 0; PPCFuncMappings[i].guest != 0; i++)
    {
        if (PPCFuncMappings[i].host)
        {
            PPC_LOOKUP_FUNC(g_base, PPCFuncMappings[i].guest) = PPCFuncMappings[i].host;
            count++;
        }
    }
    RuntimeLog("[mem] base=%p, %zu functions mapped\n", g_base, count);
    return true;
}


void XrResetGuestHeaps()
{
    // Stack guard pages back to read/write (TitleHeapAlloc zeroes what it hands out).
    DWORD old;
    VirtualProtect(g_base + 0x40000000u, g_virtualHeap.Top() - 0x40000000u, PAGE_READWRITE, &old);
    VirtualProtect(g_base + 0x10000000u, g_virtualLowHeap.Top() - 0x10000000u, PAGE_READWRITE, &old);
    GuestAllocations().RemoveRange(0x10000000u, 0x7F000000u);
    g_virtualLowHeap.Reset();
    GuestAllocations().RemoveRange(0xA0000000u, 0xC0000000u);
    g_virtualHeap.Reset();
    g_physicalHeap.Reset();
}
