// Flat image loader. The image is the decrypted, decompressed default.xex laid out at its virtual
// addresses (tools/xex_dump); it must be the exact image generated/ was recompiled from.
#include <windows.h>
#include <bcrypt.h>
#include <cstdio>
#include <fstream>
#include <xr/config.h>
#include <xr/image_loader.h>

static std::string Sha256(const uint8_t* data, size_t size)
{
    BCRYPT_ALG_HANDLE alg;
    BCRYPT_HASH_HANDLE hash;
    uint8_t digest[32];
    BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0);
    BCryptCreateHash(alg, &hash, nullptr, 0, nullptr, 0, 0);
    BCryptHashData(hash, (PUCHAR)data, (ULONG)size, 0);
    BCryptFinishHash(hash, digest, 32, 0);
    BCryptDestroyHash(hash);
    BCryptCloseAlgorithmProvider(alg, 0);
    std::string hex;
    char tmp[3];
    for (uint8_t b : digest)
    {
        snprintf(tmp, 3, "%02x", b);
        hex += tmp;
    }
    return hex;
}

ImageLoadResult LoadFlatImage(const std::filesystem::path& img, uint8_t* guestBase, std::string* actualSha256)
{
    std::error_code ec;
    if (!std::filesystem::is_regular_file(img, ec))
        return ImageLoadResult::NotFound;
    const XrTitleConfig& cfg = XrConfig();
    if (!cfg.imageSize || std::filesystem::file_size(img, ec) != cfg.imageSize)
        return ImageLoadResult::WrongSize;

    uint8_t* dst = guestBase + cfg.imageBase;
    std::ifstream f(img, std::ios::binary);
    if (!f.read((char*)dst, cfg.imageSize))
        return ImageLoadResult::NotFound;

    std::string sha = Sha256(dst, cfg.imageSize);
    if (actualSha256)
        *actualSha256 = sha;
    return cfg.imageSha256.empty() || _stricmp(sha.c_str(), cfg.imageSha256.c_str()) == 0 ? ImageLoadResult::Ok
                                                                                    : ImageLoadResult::WrongHash;
}

const char* ImageLoadResultName(ImageLoadResult r)
{
    switch (r)
    {
    case ImageLoadResult::Ok: return "ok";
    case ImageLoadResult::NotFound: return "file not found";
    case ImageLoadResult::WrongSize: return "wrong size (not XrConfig().imageSize)";
    case ImageLoadResult::WrongHash: return "wrong SHA-256 (not the image generated/ was recompiled from)";
    }
    return "unknown";
}
