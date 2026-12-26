// SPDX-License-Identifier: MIT
// Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
//
// sys/mman.h for MinGW-w64, which has none. src/counter.cpp takes zeroed pages straight from the
// system and gives them back (class Pages): private, anonymous, read and write, nothing else.
// mmap() in ts_compat.cpp does exactly that with VirtualAlloc() and refuses every other request.
#pragma once
#include <cstddef>
#define PROT_NONE     0x0
#define PROT_READ     0x1
#define PROT_WRITE    0x2
#define MAP_PRIVATE   0x02
#define MAP_ANONYMOUS 0x20
#define MAP_FAILED    (reinterpret_cast<void*>(-1))
void* mmap(void* address, std::size_t length, int prot, int flags, int fd, long long offset);
int munmap(void* address, std::size_t length);
