// Tests for include/xmt/memtrack.h (no recompiled game needed). Built and run by tests/build_tests.bat.
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <xmt/memtrack.h>

static int g_failed, g_checks;
#define CHECK(c)                                                                \
    do                                                                          \
    {                                                                           \
        g_checks++;                                                             \
        if (!(c))                                                               \
        {                                                                       \
            g_failed++;                                                         \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c);                 \
        }                                                                       \
    } while (0)

static xmt::Options Opts()
{
    xmt::Options o;
    o.skip = { { 0x82100000, 0x82100100 } };
    o.marksMB = { 1, 2 };
    o.periodMs = 1000;
    o.minLiveBytes = 0;
    o.minChurnBytes = 0;
    return o;
}

static void LiveAndPeak()
{
    xmt::Tracker t(Opts());
    const xmt::Chain a{ 0x82000010, 0x82000020, 0 }, b{ 0x82000030, 0, 0 };
    t.Add(0x40000000, 1000, 1, a, 0);
    t.Add(0x40001000, 500, 2, b, 0);
    CHECK(t.Live() == 1500 && t.Blocks() == 2);
    t.Remove(0x40000000, 0);
    CHECK(t.Live() == 500 && t.Peak() == 1500 && t.Blocks() == 1);
    t.Remove(0x40000000, 0); // double free / unknown pointer: ignored
    CHECK(t.Live() == 500);
    t.Add(0x40001000, 200, 2, a, 0); // reused without a free we saw: the old block is dropped
    CHECK(t.Live() == 200 && t.Blocks() == 1);
}

static void MarksAndPeriod()
{
    xmt::Tracker t(Opts());
    const xmt::Chain a{ 0x82000010, 0, 0 };
    std::string r = t.Add(0x40000000, 512 << 10, 7, a, 0);
    CHECK(r.empty());
    r = t.Add(0x40100000, 600 << 10, 7, a, 10);
    CHECK(r.rfind("[memtrack] crossed 1 MB at 0 s: live 1 MB", 0) == 0);
    CHECK(r.find("[memtrack]   82000010 <- 00000000 <- 00000000 tag 7: live 1.1 MB") != std::string::npos);
    CHECK(r.find("[memtrack] + 82000010") != std::string::npos);
    r = t.Remove(0x40100000, 500);
    CHECK(r.empty());
    r = t.Remove(0x40000000, 1500);
    CHECK(r.rfind("[memtrack] 2 s: live 0 MB peak 1 MB blocks 0 | tags 7:0", 0) == 0);
}

static void Walk()
{
    // Guest stack: frame 0x70000100 -> back chain 0x70000200 (return 0x82100010, a skipped wrapper, at 0x700001F8)
    // -> 0x70000300 (return 0x82000444 at 0x700002F8) -> 0x70000400 (return 0x82000555) -> 0 (end).
    std::map<uint32_t, uint32_t> mem = { { 0x70000100, 0x70000200 }, { 0x700001F8, 0x82100010 },
        { 0x70000200, 0x70000300 }, { 0x700002F8, 0x82000444 }, { 0x70000300, 0x70000400 },
        { 0x700003F8, 0x82000555 }, { 0x70000400, 0 } };
    auto load = [&](uint32_t a) { auto it = mem.find(a); return it == mem.end() ? 0u : it->second; };
    xmt::Tracker t(Opts());
    xmt::Chain c = t.Walk(0x82100004, 0x70000100, load); // lr inside the wrapper: skipped too
    CHECK(c[0] == 0x82000444 && c[1] == 0x82000555 && c[2] == 0);
    c = t.Walk(0x82000111, 0x70000100, load);
    CHECK(c[0] == 0x82000111 && c[1] == 0x82000444 && c[2] == 0x82000555);
    c = t.Walk(0x82000111, 0x00001000, load); // not a stack address: lr only
    CHECK(c[0] == 0x82000111 && c[1] == 0);
}

static void HexTags()
{
    xmt::Options o = Opts();
    o.prefix = "[geartrack]";
    o.hexTags = true;
    o.periodMs = 0;
    xmt::Tracker t(o);
    const std::string r = t.Add(0x40000000, 3 << 20, 0x83E11C14, { 0x82000010, 0, 0 }, 5);
    CHECK(r.find("| tags 83E11C14:3") != std::string::npos);
}

int main()
{
    LiveAndPeak();
    MarksAndPeriod();
    Walk();
    HexTags();
    printf("%d/%d checks passed\n", g_checks - g_failed, g_checks);
    return g_failed ? 1 : 0;
}
