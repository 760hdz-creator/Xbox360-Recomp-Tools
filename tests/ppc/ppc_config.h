// Stand-in for a game's generated/ppc_config.h: the library's own tests only need the layout macros.
#pragma once
#ifndef PPC_CONFIG_H_INCLUDED
#define PPC_CONFIG_H_INCLUDED
#define PPC_IMAGE_BASE 0x82000000ull
#define PPC_IMAGE_SIZE 0x2160000ull
#define PPC_CODE_BASE 0x824C0000ull
#define PPC_CODE_SIZE 0x199C2F4ull
#endif
