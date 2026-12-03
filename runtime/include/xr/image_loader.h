// Loads the flat image (installer/xex_dump output) into guest memory.
#pragma once
#include <cstdint>
#include <filesystem>
#include <string>


enum class ImageLoadResult { Ok, NotFound, WrongSize, WrongHash };

// Copies `img` to guestBase + XrConfig().imageBase. Its size must be XrConfig().imageSize and, when
// XrConfig().imageSha256 is set, its SHA-256 must match. actualSha256 gets the file's hash.
ImageLoadResult LoadFlatImage(const std::filesystem::path& img, uint8_t* guestBase, std::string* actualSha256);

const char* ImageLoadResultName(ImageLoadResult r);
