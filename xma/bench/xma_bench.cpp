// xma_bench: decode an XMA stream offline, two ways, and compare them.
//
//   xma_bench IN.xma [--channels 1|2] [--rate HZ] [--wav OUT.wav] [--mode frame|packet|both] [--quiet]
//   xma_bench IN.xma --probe
//
// frame  : the runtime's path. Frames are cut out of the packets by xma_frames.h (ReadFrame), the way an XMA
//          hardware context reads them, and fed one by one to scda_xma_decode_frame.
// packet : FFmpeg's own packet parser (scda_xma_decode_packet), which finds the frames itself.
// both   : runs both and compares the PCM sample by sample. Any difference means the runtime's frame walk and
//          FFmpeg's disagree about where frames are: the usual cause of clicks, skips and "broken frame" runs.
//
// probe  : tries mono and stereo at each sample rate class and lists the setups whose every frame decodes. The
//          decoder reads frames differently above and below 32 kHz, so a wrong guess fails almost every frame.
// A runtime dump name (loop_ctxN_..._chC_RATE.xma, written with XR_DUMP_XMA=<dir>) gives channels and rate;
// otherwise pass them (default 1 channel, 48000 Hz). --quiet hides FFmpeg's own error messages.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <regex>
#include <string>
#include <vector>
#include "xma_decoder.h"
#include "xma_frames.h"

struct Result
{
    std::vector<int16_t> pcm;
    int frames = 0, failed = 0, padding = 0, missing = 0;
};

static Result DecodeFrames(const std::vector<uint8_t>& data, int channels, int rate)
{
    Result r;
    const uint32_t packets = uint32_t(data.size() / xma::kPacketBytes);
    auto packet = [&](uint32_t n) -> const uint8_t* { return n < packets ? data.data() + size_t(n) * xma::kPacketBytes : nullptr; };
    ScdaXmaStream* s = scda_xma_open(channels, rate);
    if (!s)
    {
        fprintf(stderr, "no XMA decoder (built without FFmpeg?)\n");
        exit(2);
    }
    static uint8_t frame[xma::kMaxFrameBits / 8 + 1];
    int16_t samples[512 * 2];
    uint32_t pos = packets ? xma::FirstFrameBit(packet(0)) : 0;
    while (pos / xma::kPacketBits < packets)
    {
        uint32_t next = 0;
        const int bits = xma::ReadFrame(packet, pos, frame, &next);
        if (bits < 0)
        {
            r.missing++;
            break;
        }
        if (bits == 0)
            r.padding++;
        else
        {
            const int n = scda_xma_decode_frame(s, frame, bits, samples, 512);
            if (n < 0)
                r.failed++;
            else
            {
                r.frames++;
                r.pcm.insert(r.pcm.end(), samples, samples + n * channels);
            }
        }
        if (next <= pos)
            break;
        pos = next;
    }
    scda_xma_close(s);
    return r;
}

static Result DecodePackets(const std::vector<uint8_t>& data, int channels, int rate)
{
    Result r;
    ScdaXmaStream* s = scda_xma_open(channels, rate);
    if (!s)
        exit(2);
    std::vector<int16_t> out(512 * 2 * 128);
    for (size_t off = 0; off + xma::kPacketBytes <= data.size(); off += xma::kPacketBytes)
    {
        const int n = scda_xma_decode_packet(s, data.data() + off, out.data(), 512 * 128);
        if (n < 0)
            r.failed++;
        else
        {
            r.frames += n / 512;
            r.pcm.insert(r.pcm.end(), out.begin(), out.begin() + size_t(n) * channels);
        }
    }
    scda_xma_close(s);
    return r;
}

static void WriteWav(const char* path, const std::vector<int16_t>& pcm, int channels, int rate)
{
    FILE* f = fopen(path, "wb");
    if (!f)
    {
        fprintf(stderr, "cannot write %s\n", path);
        exit(1);
    }
    const uint32_t bytes = uint32_t(pcm.size() * 2);
    auto u32 = [&](uint32_t v) { fwrite(&v, 4, 1, f); };
    auto u16 = [&](uint16_t v) { fwrite(&v, 2, 1, f); };
    fwrite("RIFF", 1, 4, f), u32(36 + bytes), fwrite("WAVEfmt ", 1, 8, f), u32(16), u16(1), u16(uint16_t(channels));
    u32(uint32_t(rate)), u32(uint32_t(rate * channels * 2)), u16(uint16_t(channels * 2)), u16(16);
    fwrite("data", 1, 4, f), u32(bytes), fwrite(pcm.data(), 2, pcm.size(), f);
    fclose(f);
}

static void Print(const char* what, const Result& r, int channels, int rate)
{
    printf("%-7s %d frames decoded, %d failed, %d padding stops%s, %zu samples (%.2f s)\n", what, r.frames, r.failed,
        r.padding, r.missing ? ", stream cut off at the end" : "", r.pcm.size() / channels,
        double(r.pcm.size()) / channels / rate);
}

int main(int argc, char** argv)
{
    if (argc < 2)
    {
        printf("usage: xma_bench IN.xma [--channels 1|2] [--rate HZ] [--wav OUT.wav] [--mode frame|packet|both] [--quiet]\n"
               "       xma_bench IN.xma --probe\n");
        return 1;
    }
    int channels = 1, rate = 48000;
    std::string mode = "both";
    const char* wav = nullptr;
    std::smatch m;
    const std::string in = argv[1];
    if (std::regex_search(in, m, std::regex(R"(_ch(\d)_(\d+)\.xma$)")))
        channels = std::stoi(m[1]), rate = std::stoi(m[2]);
    bool probe = false;
    for (int i = 2; i < argc; i++)
    {
        if (!strcmp(argv[i], "--quiet"))
            scda_xma_quiet();
        else if (!strcmp(argv[i], "--probe"))
            probe = true, scda_xma_quiet();
        else if (i + 1 >= argc)
        {
            fprintf(stderr, "%s needs a value\n", argv[i]);
            return 1;
        }
        else if (!strcmp(argv[i], "--channels")) channels = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--rate")) rate = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--wav")) wav = argv[++i];
        else if (!strcmp(argv[i], "--mode")) mode = argv[++i];
        else
        {
            fprintf(stderr, "unknown option %s\n", argv[i]);
            return 1;
        }
    }
    if ((channels != 1 && channels != 2) || rate <= 0 || (mode != "frame" && mode != "packet" && mode != "both"))
    {
        fprintf(stderr, "channels must be 1 or 2, rate > 0, mode frame|packet|both\n");
        return 1;
    }
    FILE* f = fopen(argv[1], "rb");
    if (!f)
    {
        fprintf(stderr, "cannot open %s\n", argv[1]);
        return 1;
    }
    std::vector<uint8_t> data;
    uint8_t buf[65536];
    for (size_t n; (n = fread(buf, 1, sizeof(buf), f)) > 0;)
        data.insert(data.end(), buf, buf + n);
    fclose(f);
    printf("%s: %zu packets, %d channel(s), %d Hz\n", argv[1], data.size() / xma::kPacketBytes, channels, rate);

    if (probe)
    {
        int clean = 0;
        for (int ch = 1; ch <= 2; ch++)
            for (int hz : { 48000, 44100, 32000, 24000, 22050, 16000 })
            {
                const Result t = DecodeFrames(data, ch, hz);
                if (t.frames && !t.failed)
                    printf("decodes cleanly as %s %d Hz (%d frames)\n", ch == 2 ? "stereo" : "mono", hz, t.frames), clean++;
            }
        if (!clean)
            printf("no setup decodes every frame: not XMA, a multi-stream file, or a damaged stream\n");
        else
            printf("(the bitstream does not record its rate: setups listed together decode to the same samples)\n");
        return clean ? 0 : 3;
    }
    Result fr, pk;
    if (mode != "packet")
        Print("frame", fr = DecodeFrames(data, channels, rate), channels, rate);
    if (mode != "frame")
        Print("packet", pk = DecodePackets(data, channels, rate), channels, rate);
    int status = (fr.failed || pk.failed) ? 3 : 0;
    if (mode == "both")
    {
        const size_t n = std::min(fr.pcm.size(), pk.pcm.size());
        size_t first = n;
        int maxDiff = 0;
        for (size_t i = 0; i < n; i++)
        {
            const int d = abs(int(fr.pcm[i]) - int(pk.pcm[i]));
            if (d && first == n)
                first = i;
            maxDiff = std::max(maxDiff, d);
        }
        if (fr.pcm.size() == pk.pcm.size() && !maxDiff)
            printf("SAME: the runtime's frame walk and FFmpeg's packet parser give identical PCM\n");
        else
        {
            printf("DIFFERENT: %zu vs %zu samples, max difference %d", fr.pcm.size(), pk.pcm.size(), maxDiff);
            if (first < n)
                printf(", first at sample %zu (%.3f s)", first / channels, double(first) / channels / rate);
            printf("\n");
            status = 4;
        }
    }
    if (wav)
        WriteWav(wav, mode == "packet" ? pk.pcm : fr.pcm, channels, rate), printf("wav -> %s\n", wav);
    return status;
}
