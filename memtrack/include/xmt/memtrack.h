// Guest heap tracker core: who holds a recompiled game's heap memory, over time. Header-only, no dependency on
// the recompiler: the generated hooks (memtrack_gen.py) feed it pointers, sizes, tags and caller chains.
//
// Each live block is keyed by its caller chain: the first three guest return addresses outside the allocator's own
// wrappers (Options::skip), so "operator new" style wrappers still show who called them. Report lines
// (memtrack_report.py reads them and names the addresses):
//   <prefix> <T> s: live X MB peak Y MB blocks N | tags <tag>:<MB> ...          every period
//   <prefix> crossed <M> MB at <T> s: ...                                       at each Options::marksMB
//   <prefix>   <ret> <- <ret> <- <ret> tag <t>: live .. MB peak .. MB total .. MB blocks n    top live chains
//   <prefix> + <ret> <- ...                                                     top chains by total allocated (churn)
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

namespace xmt
{
using Chain = std::array<uint32_t, 3>;

struct Range
{
    uint32_t lo, hi; // [lo, hi)
};

struct Options
{
    const char* prefix = "[memtrack]";
    std::vector<Range> skip;                 // return addresses left out of chains (allocator wrappers)
    uint32_t codeLo = 0x82000000, codeHi = 0x84000000; // a return address outside this ends the walk
    std::vector<uint64_t> marksMB = { 256, 384, 512, 768, 1024 };
    uint32_t periodMs = 20000;
    size_t topPeriodic = 8, topMark = 25;
    uint64_t minLiveBytes = 256u << 10, minChurnBytes = 1u << 20;
    bool hexTags = false;                    // tags are pointers (allocator objects) rather than small numbers
};

class Tracker
{
public:
    explicit Tracker(Options o) : m_o(std::move(o)) {}

    bool Skipped(uint32_t ret) const
    {
        for (const Range& r : m_o.skip)
            if (ret >= r.lo && ret < r.hi)
                return true;
        return false;
    }

    // Caller chain from the link register and the guest stack: [r1] is the caller's frame (back chain), and the
    // return address into the caller's caller sits at [frame - 8] (MSVC PPC frames save LR there).
    template <class Load32>
    Chain Walk(uint32_t lr, uint32_t sp, Load32 load) const
    {
        Chain c{};
        size_t n = 0;
        if (lr >= m_o.codeLo && lr < m_o.codeHi && !Skipped(lr))
            c[n++] = lr;
        uint32_t f = sp;
        for (int depth = 0; depth < 16 && n < 3; depth++)
        {
            if (f < 0x10000000 || f >= 0x80000000)
                break;
            const uint32_t prev = load(f);
            if (prev <= f || prev >= 0x80000000)
                break;
            const uint32_t ret = load(prev - 8);
            if (ret < m_o.codeLo || ret >= m_o.codeHi)
                break;
            if (!Skipped(ret))
                c[n++] = ret;
            f = prev;
        }
        return c;
    }

    // Both return the report text to log (often empty). Log it after the call, outside any allocator lock.
    std::string Add(uint32_t ptr, uint32_t size, uint32_t tag, const Chain& chain, uint64_t nowMs)
    {
        std::lock_guard lock(m_mutex);
        auto [it, fresh] = m_chainIx.try_emplace(chain, uint32_t(m_chains.size()));
        if (fresh)
            m_chains.push_back({ chain, tag });
        if (auto old = m_blocks.find(ptr); old != m_blocks.end()) // reused without a free we saw
            Drop(old->second);
        ChainStat& c = m_chains[it->second];
        m_blocks[ptr] = { size, tag, it->second };
        c.live += size, c.total += size, c.blocks++;
        c.peak = std::max(c.peak, c.live);
        m_tagLive[tag] += size;
        m_live += size;
        m_peak = std::max(m_peak, m_live);
        return Tick(nowMs);
    }

    std::string Remove(uint32_t ptr, uint64_t nowMs)
    {
        std::lock_guard lock(m_mutex);
        auto it = m_blocks.find(ptr);
        if (it == m_blocks.end())
            return {};
        Drop(it->second);
        m_blocks.erase(it);
        return Tick(nowMs);
    }

    std::string Report(const char* head, size_t topN)
    {
        std::lock_guard lock(m_mutex);
        return ReportLocked(head, topN);
    }

    uint64_t Live() const { std::lock_guard lock(m_mutex); return m_live; }
    uint64_t Peak() const { std::lock_guard lock(m_mutex); return m_peak; }
    size_t Blocks() const { std::lock_guard lock(m_mutex); return m_blocks.size(); }

private:
    struct Block
    {
        uint32_t size, tag, chain;
    };
    struct ChainStat
    {
        Chain chain;
        uint32_t tag;
        uint64_t live = 0, peak = 0, total = 0;
        uint32_t blocks = 0;
    };
    struct ChainHash
    {
        size_t operator()(const Chain& c) const { return (size_t(c[0]) * 0x9E3779B1u) ^ (size_t(c[1]) << 16) ^ c[2]; }
    };

    void Drop(const Block& b)
    {
        ChainStat& c = m_chains[b.chain];
        c.live -= b.size, c.blocks--;
        m_tagLive[b.tag] -= b.size;
        m_live -= b.size;
    }

    std::string Tick(uint64_t now)
    {
        if (!m_started)
            m_started = true, m_start = m_lastReport = now;
        char head[64];
        if (m_nextMark < m_o.marksMB.size() && m_live >= (m_o.marksMB[m_nextMark] << 20))
        {
            snprintf(head, sizeof(head), "crossed %llu MB at %.0f s", (unsigned long long)m_o.marksMB[m_nextMark],
                (now - m_start) / 1000.0);
            m_nextMark++;
            m_lastReport = now;
            return ReportLocked(head, m_o.topMark);
        }
        if (now - m_lastReport >= m_o.periodMs)
        {
            m_lastReport = now;
            snprintf(head, sizeof(head), "%.0f s", (now - m_start) / 1000.0);
            return ReportLocked(head, m_o.topPeriodic);
        }
        return {};
    }

    std::string ReportLocked(const char* head, size_t topN) const
    {
        char buf[256];
        std::string s;
        snprintf(buf, sizeof(buf), "%s %s: live %llu MB peak %llu MB blocks %zu | tags", m_o.prefix, head,
            (unsigned long long)(m_live >> 20), (unsigned long long)(m_peak >> 20), m_blocks.size());
        s += buf;
        std::vector<std::pair<uint32_t, uint64_t>> tags(m_tagLive.begin(), m_tagLive.end());
        std::sort(tags.begin(), tags.end(), [](auto& a, auto& b) { return a.second != b.second ? a.second > b.second : a.first < b.first; });
        for (size_t i = 0; i < tags.size() && i < 8; i++)
        {
            snprintf(buf, sizeof(buf), m_o.hexTags ? " %08X:%llu" : " %u:%llu", tags[i].first, (unsigned long long)(tags[i].second >> 20));
            s += buf;
        }
        s += "\n";
        std::vector<const ChainStat*> v;
        v.reserve(m_chains.size());
        for (auto& c : m_chains)
            v.push_back(&c);
        auto line = [&](const char* mark, const ChainStat* c)
        {
            snprintf(buf, sizeof(buf), "%s %s %08X <- %08X <- %08X tag %u: live %.1f MB peak %.1f MB total %.1f MB blocks %u\n",
                m_o.prefix, mark, c->chain[0], c->chain[1], c->chain[2], c->tag, c->live / 1048576.0, c->peak / 1048576.0,
                c->total / 1048576.0, c->blocks);
            s += buf;
        };
        std::stable_sort(v.begin(), v.end(), [](auto* a, auto* b) { return a->live > b->live; });
        for (size_t i = 0; i < v.size() && i < topN && v[i]->live >= m_o.minLiveBytes; i++)
            line(" ", v[i]);
        // Churn: the chains that allocated the most in total (freed blocks the allocator may not have reused).
        std::stable_sort(v.begin(), v.end(), [](auto* a, auto* b) { return a->total > b->total; });
        for (size_t i = 0; i < v.size() && i < topN / 2 + 1 && v[i]->total >= m_o.minChurnBytes; i++)
            line("+", v[i]);
        return s;
    }

    Options m_o;
    mutable std::mutex m_mutex;
    std::unordered_map<uint32_t, Block> m_blocks;
    std::unordered_map<Chain, uint32_t, ChainHash> m_chainIx;
    std::vector<ChainStat> m_chains;
    std::unordered_map<uint32_t, uint64_t> m_tagLive;
    uint64_t m_live = 0, m_peak = 0;
    size_t m_nextMark = 0;
    bool m_started = false;
    uint64_t m_start = 0, m_lastReport = 0;
};
} // namespace xmt
