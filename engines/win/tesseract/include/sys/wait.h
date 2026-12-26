// SPDX-License-Identifier: MIT
// Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
//
// sys/wait.h for MinGW-w64, which has none. The status macros that src/mappolish.cpp applies to the
// value of pclose(), which the compatibility layer makes fail (-1) on Windows, and waitpid() for
// src/mappolish.cpp and src/report_graph.cpp: no child process is ever started there (see spawn.h),
// so there is none to wait for.
#pragma once
#include <errno.h>
#include <sys/types.h>
#define WNOHANG        1
#define WIFEXITED(s)   (1)
#define WEXITSTATUS(s) (s)
#define WIFSIGNALED(s) (0)
#define WTERMSIG(s)    (0)
inline pid_t waitpid(pid_t, int*, int) { errno = ECHILD; return -1; }
