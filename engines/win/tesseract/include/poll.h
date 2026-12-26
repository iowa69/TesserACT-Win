// SPDX-License-Identifier: MIT
// Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
//
// poll.h for MinGW-w64, which has none. Used by src/report_graph.cpp to read what the drawing command
// prints; no command is ever started on Windows (see spawn.h), so this is compiled and never called.
#pragma once
#include <errno.h>
#define POLLIN 0x0001
struct pollfd { int fd; short events; short revents; };
inline int poll(struct pollfd*, unsigned, int) { errno = ENOSYS; return -1; }
