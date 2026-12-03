// XrConfig storage and XrEnv (XR_<name>, else SCDA_<name>).
#include <cstdlib>
#include <string>
#include <xr/config.h>

XrTitleConfig& XrConfig()
{
    static XrTitleConfig config;
    return config;
}

const char* XrEnv(const char* name)
{
    const std::string n(name);
    if (const char* v = std::getenv(("XR_" + n).c_str()))
        return v;
    return std::getenv(("SCDA_" + n).c_str());
}
