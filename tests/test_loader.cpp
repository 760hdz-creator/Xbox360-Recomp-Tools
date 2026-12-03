#include "check.h"
#include <windows.h>
#include <fstream>
#include <xr/config.h>
#include <xr/image_loader.h>

// Synthetic images only: the library's tests never need game files.
constexpr uint32_t kTestImageSize = 0x10000;

// Guest base with only the image range committed.
static uint8_t* GuestBase()
{
    static uint8_t* base = []
    {
        auto* b = (uint8_t*)VirtualAlloc(nullptr, 0x84000000ull, MEM_RESERVE, PAGE_NOACCESS);
        VirtualAlloc(b + 0x82000000ull, kTestImageSize, MEM_COMMIT, PAGE_READWRITE);
        return b;
    }();
    return base;
}

// A kTestImageSize file starting with "MZ"; returns its path.
static std::filesystem::path WriteImage(const char* name, char fill)
{
    auto p = std::filesystem::temp_directory_path() / "xr loader (test)" / name;
    std::filesystem::create_directories(p.parent_path());
    std::vector<char> bytes(kTestImageSize, fill);
    bytes[0] = 'M', bytes[1] = 'Z';
    std::ofstream(p, std::ios::binary).write(bytes.data(), bytes.size());
    return p;
}

TEST(loader_accepts_image_with_configured_size_and_hash)
{
    XrConfig().imageSize = kTestImageSize;
    XrConfig().imageSha256.clear();
    std::string sha;
    const auto img = WriteImage("good.img", 1);
    CHECK(LoadFlatImage(img, GuestBase(), &sha) == ImageLoadResult::Ok); // no hash configured: accepted
    CHECK_EQ(sha.size(), (size_t)64);
    CHECK_EQ(GuestBase()[0x82000000], 'M');
    XrConfig().imageSha256 = sha;
    CHECK(LoadFlatImage(img, GuestBase(), nullptr) == ImageLoadResult::Ok);
    XrConfig().imageSha256.clear();
}

// Stale or foreign image, in a path with spaces and parentheses.
TEST(loader_rejects_foreign_image)
{
    XrConfig().imageSize = kTestImageSize;
    std::string good;
    LoadFlatImage(WriteImage("good.img", 1), GuestBase(), &good);
    XrConfig().imageSha256 = good;
    std::string sha;
    CHECK(LoadFlatImage(WriteImage("other.img", 2), GuestBase(), &sha) == ImageLoadResult::WrongHash);
    CHECK(sha != good);
    XrConfig().imageSha256.clear();
}

TEST(loader_rejects_short_file)
{
    XrConfig().imageSize = kTestImageSize;
    auto tmp = std::filesystem::temp_directory_path() / "xr_short.img";
    std::ofstream(tmp, std::ios::binary) << "x";
    CHECK(LoadFlatImage(tmp, GuestBase(), nullptr) == ImageLoadResult::WrongSize);
}

TEST(loader_rejects_unconfigured_size)
{
    XrConfig().imageSize = 0;
    CHECK(LoadFlatImage(WriteImage("good.img", 1), GuestBase(), nullptr) == ImageLoadResult::WrongSize);
}

TEST(loader_reports_missing_file)
{
    CHECK(LoadFlatImage("C:/nonexistent/default.img", GuestBase(), nullptr) == ImageLoadResult::NotFound);
}
