// SPDX-License-Identifier: MIT
// Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
//
// spawn.h for MinGW-w64, which has none. The engine starts another program in two places, both only
// when it is asked to and never by this program (tesseract_win/settings_map.py):
//
//   src/mappolish.cpp     a read mapper (minimap2, bwa) for the read audit of --evaluate
//   src/report_graph.cpp  the drawing command of the graph figure (Plastr and Node.js)
//
// Both hand a command line to /bin/sh, which Windows does not have. Neither can change contigs.fasta:
// they only add to report.html and report.json. posix_spawn() therefore fails with ENOSYS and the
// engine says in its own words that the mapper, or the figure, could not be started.
#pragma once
#include <errno.h>
#include <sys/types.h>
#define POSIX_SPAWN_SETPGROUP 0x02
typedef struct { int unused; } posix_spawn_file_actions_t;
typedef struct { int unused; } posix_spawnattr_t;
inline int posix_spawn_file_actions_init(posix_spawn_file_actions_t*) { return 0; }
inline int posix_spawn_file_actions_destroy(posix_spawn_file_actions_t*) { return 0; }
inline int posix_spawn_file_actions_adddup2(posix_spawn_file_actions_t*, int, int) { return 0; }
inline int posix_spawn_file_actions_addclose(posix_spawn_file_actions_t*, int) { return 0; }
inline int posix_spawn_file_actions_addopen(posix_spawn_file_actions_t*, int, const char*, int, int) { return 0; }
inline int posix_spawnattr_init(posix_spawnattr_t*) { return 0; }
inline int posix_spawnattr_destroy(posix_spawnattr_t*) { return 0; }
inline int posix_spawnattr_setpgroup(posix_spawnattr_t*, int) { return 0; }
inline int posix_spawnattr_setflags(posix_spawnattr_t*, short) { return 0; }
inline int posix_spawn(pid_t*, const char*, const posix_spawn_file_actions_t*, const posix_spawnattr_t*,
                       char* const*, char* const*) { return ENOSYS; }
