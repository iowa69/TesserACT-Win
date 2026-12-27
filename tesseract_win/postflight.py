# SPDX-License-Identifier: MIT
# Copyright (c) 2026 IOWA-BioTech - Giovanni Lorenzin
"""After the engine: the second attempts and the postflight of bash ``tesseract`` 1.9.2.

``assemble`` runs the engine as the script does: once, and then again where the script
does it. ``thin_retry_needed`` decides whether an assembly that came out almost empty is
tried once more with the short k ladder; ``gc_retry_needed`` whether a library with GC
coverage bias is assembled again with the GC-robust profile. The first attempt is put
aside, and put back when the second one fails. ``summarise`` checks the output folder and
writes ``SUMMARY.txt`` and ``assembly_stats.tsv`` exactly as the script writes them on a
machine without a read mapper. ``detected_organism`` reads the organism call out of
``report.json`` the way the script does.

The specification is ``docs/superpowers/audits/wrapper-port.md`` (sections 5 to 8 and the
quirk register in section 9). Engine output is read as bytes; ``report.json`` is searched
as text and never parsed, because that is what decides the script's verdicts.

``PROFILE_ENV`` is the one place that records the nine settings the wrapper gives the
engine through its environment, and ``DETECT_REPORT_ENV`` / ``DETECT_SKETCH_ENV`` name the
two more it adds when the detection sketch is there.

``wording="upstream"`` reproduces the script byte for byte. ``wording="windows"`` (the
default) is the Windows edition. It keeps every check name, verdict and number and
differs in these places only:

* the ``map-back`` line says that map-back is not included in the Windows edition and
  that the k-mer self-check above covers completeness (the second half only when that
  self-check line was printed);
* the organism hint is information only: ``the reads look like Escherichia coli``, the
  species name in full, with no word about models or commands;
* the ``GC bias`` line of a biased library that was not assembled again ends without the
  advice to use a command line option;
* F4  a failed engine is reported as ``N (see OUT/assembly.log)``. The script names
  ``OUT.log``, a file that does not exist;
* F5  a CR at the end of a line of ``contigs.fasta``, ``p2_self_qa.tsv`` or the log is not data.
  The engines are built to write LF, so this changes nothing unless a build gets that
  wrong; then the script's rule would call every contig line malformed.

Deliberate departures in both wordings (audit section 9, "fix deliberately"):

* F2  the genome size must be a positive decimal number, otherwise ``ValueError``;
* F3  numbers are always printed with ``.``, whatever the locale.

Not ported, because the Windows edition has none of them: organism models
(``--organism``), the read map-back with ``bwa`` or ``minimap2``, and the options
``--gc-robust``, ``--self-calibration``, ``--evaluate``, ``--graph-figure`` and
``--ledger``. The first three stay at ``auto``, as when nobody gives them; for the evaluation that
means off on a computer without a read mapper, and it does not change ``contigs.fasta``.
``--graph-figure`` is ``auto`` too: ``report.html`` shows the assembly graph, drawn by the browser that
opens it. Only the separate file ``graph.svg`` (``on``) needs other programs.
"""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, replace
from typing import Callable, FrozenSet, Iterable, List, Optional, Sequence, Tuple, Union

from . import fsutil
from .readcheck import (DEFAULT_GENOME_MB, WORDINGS, CheckLine, encode_text, genome_size_text,
                        write_text_exact)
from .versions import TESSERACT_VERSION

__all__ = [
    "PROFILE_ENV", "DETECT_REPORT_ENV", "DETECT_SKETCH_ENV", "detect_env",
    "ORGANISM_GENOME_MB", "ORGANISM_NAMES", "RETRY_KMERS", "RETRY_ARGS", "FIRST_ATTEMPT_DIR",
    "GC_PROFILE_ENV", "GC_BIAS_MIN", "GC_FIRST_ATTEMPT_DIR", "ATTEMPT_DIRS",
    "RetryDecision", "GcDecision", "Attempts", "ContigStats", "RunFacts", "Postflight",
    "assemble", "thin_retry_needed", "gc_bias", "gc_retry_needed", "files_before",
    "keep_first_attempt", "restore_first_attempt", "detected_organism", "contig_statistics",
    "engine_version_line", "summarise",
]

PathLike = Union[str, "os.PathLike[str]"]

# --------------------------------------------------------------------------- constants

#: The profile of the wrapper: what ``tesseract`` 1.9.2 sets in the engine's environment on
#: every run (verified circles, library check, PhiX label, end audit, lower-case tips,
#: k-mer self-check, provenance, and depth normalisation that recovers high-copy plasmids).
PROFILE_ENV: Tuple[Tuple[str, str], ...] = (
    ("TESSERACT_P2_LIBGUARD", "1"),
    ("TESSERACT_P2_CIRC", "verify"),
    ("TESSERACT_P2_SPIKEIN", "1"),
    ("TESSERACT_P2_ENDS", "1"),
    ("TESSERACT_P2_TIPS_LOWERCASE", "1"),
    ("TESSERACT_P2_SELF_QA", "1"),
    ("TESSERACT_P2_PROVENANCE", "1"),
    ("TESSERACT_DEEP_NORM", "30"),
    ("TESSERACT_DEEP_NORM_MATE", "both"),
)
#: Added only when the detection sketch (``om2detect.sketch``) was found.
DETECT_REPORT_ENV = "TESSERACT_P2_DETECT_REPORT"
DETECT_SKETCH_ENV = "TESSERACT_P2_DETECT_SKETCH"


def detect_env(sketch_path: str) -> Tuple[Tuple[str, str], ...]:
    """The two detection variables for a sketch that exists; nothing for ``""``."""
    if not sketch_path:
        return ()
    return ((DETECT_REPORT_ENV, "1"), (DETECT_SKETCH_ENV, sketch_path))


#: Organisms the engine can call, with the genome size (Mb, as text) the size check uses.
ORGANISM_GENOME_MB = {"kpneumoniae": "5.5", "ecoli": "5.1", "ecloacae": "5.0", "abaumannii": "4.0",
                      "paeruginosa": "6.6", "saureus": "2.8", "efaecium": "3.0", "senterica": "4.9"}
#: Their names in full, for the Windows wording of the hint and for the screen.
ORGANISM_NAMES = {"kpneumoniae": "Klebsiella pneumoniae", "ecoli": "Escherichia coli",
                  "ecloacae": "Enterobacter cloacae complex", "abaumannii": "Acinetobacter baumannii",
                  "paeruginosa": "Pseudomonas aeruginosa", "saureus": "Staphylococcus aureus",
                  "efaecium": "Enterococcus faecium", "senterica": "Salmonella enterica"}

RETRY_KMERS = "21,33,55"                 #: the short ladder of the second attempt
#: Arguments of the second attempt. They go right after ``-t N``, before any other argument.
RETRY_ARGS: Tuple[str, str] = ("-k", RETRY_KMERS)
FIRST_ATTEMPT_DIR = "attempt1_default_k"  #: where the first attempt is kept, inside the output folder
RETRY_FRACTION = 0.2                     #: retry when the contigs hold less than this share of the genome
RETRY_KMER_DEPTH = 2                     #: ... and the log reports a k-mer depth below this
SIZE_LOW, SIZE_HIGH = 0.8, 1.3           #: WARN size outside this ratio of the expected genome size

#: Added to the profile for the assembly of a library with GC coverage bias (``GC_PROFILE`` of the
#: script, and the self-calibration that rides with it when nobody chose otherwise).
GC_PROFILE_ENV: Tuple[Tuple[str, str], ...] = (
    ("TESSERACT_EC_RELATIVE", "0.1"),
    ("TESSERACT_BUBBLE_RELATIVE", "0.3"),
    ("TESSERACT_GC_AWARE_REPEAT", "1"),
    ("TESSERACT_CROSS_SOURCE_EXCLUSION", "1"),
    ("TESSERACT_SELFCAL", "1"),
)
GC_BIAS_MIN = "1.8"                      #: a library is assembled again from this gc_bias on
GC_FIRST_ATTEMPT_DIR = "attempt1_gc_default"     #: where the first attempt is kept then
ATTEMPT_DIRS = (FIRST_ATTEMPT_DIR, GC_FIRST_ATTEMPT_DIR)
SHORT_PIECES_MIN = 1000                  #: WARN self-check from this much sequence only in short pieces

_SETTINGS_LINE = ("  settings standard (read-verified circles, library check, PhiX label, "
                  "small-plasmid recovery, self-check)")
_MAP_BACK = {
    "upstream": "skipped: install bwa or minimap2 to measure how many reads map back",
    "windows": "not included in the Windows edition",
}
_MAP_BACK_COVERED = "; the k-mer self-check above covers completeness"
_THIN_DATA = ("the default k ladder assembled almost nothing; this result uses k = 21,33,55 (the first "
              "attempt is in attempt1_default_k/). Expect a fragmented assembly: sequence more deeply if you can")
_THIN_FAILED = ("the short-k-ladder retry failed (log: attempt1_default_k.failed.log); this result is the first "
                "assembly")
_GC_MORE_DEPTH = "%sx more depth at the GC-rich tail than at the median GC: "
_VALID_BASES = re.compile(rb"[^ACGTNacgtn]")
_AWK_NUMBER = re.compile(rb"[ \t\n\r\f\v]*([+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)")
_PLAIN_NUMBER = re.compile(rb"[0-9]+\.?[0-9]*|\.[0-9]+")
_WHOLE_NUMBER = re.compile(rb"[ \t]*[+-]?[0-9]+[ \t]*")


# --------------------------------------------------------------------------- small helpers

def _text(data: bytes) -> str:
    return data.decode("utf-8", "surrogateescape")


def _read(path: str) -> Optional[bytes]:
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError:
        return None


def _non_empty(path: str) -> bool:
    """``[ -s path ]``."""
    try:
        return os.path.getsize(path) > 0
    except OSError:
        return False


def _awk_number(text: bytes) -> float:
    """A text as awk reads a number: the longest numeric start, 0 when there is none."""
    match = _AWK_NUMBER.match(text)
    return float(match.group(1)) if match else 0.0


def engine_version_line(output: Union[str, bytes]) -> str:
    """Of what ``tesseract-asm --version`` printed, the first line that holds ``TesserACT``.

    That is the text :func:`summarise` wants as ``engine_version``. ``""`` when there is none.
    """
    text = output.decode("utf-8", "replace") if isinstance(output, bytes) else output
    for line in text.split("\n"):
        if "TesserACT" in line:
            return line.rstrip("\r")
    return ""


# --------------------------------------------------------------------------- thin-data retry

@dataclass(frozen=True)
class RetryDecision:
    """What :func:`thin_retry_needed` found. Truthy when the second attempt is due."""
    needed: bool
    assembled_bp: int            #: bases in ``contigs.fasta`` (0 when it is missing)
    wanted_bp: int               #: a fifth of the expected genome
    kmer_depth: Optional[str]    #: the last ``k-mer depth`` of ``assembly.log``, as text; None: not there
    message: str                 #: the line the script prints before it retries ("" when not needed)

    def __bool__(self) -> bool:
        return self.needed


def _assembled_bases(path: str) -> int:
    """``grep -v '^>' contigs.fasta | tr -d '\\n' | wc -c``."""
    data = _read(path)
    if not data:
        return 0
    return sum(len(line) for line in data.split(b"\n") if not line.startswith(b">"))


def _kmer_depth(path: str) -> Optional[str]:
    """The last ``k-mer depth  N.Nx`` of the log; None when there is none or it has no digits."""
    data = _read(path)
    if not data:
        return None
    found = re.findall(rb"k-mer depth *([0-9.]*)x", data)
    if not found or not found[-1]:
        return None
    return found[-1].decode("ascii")


def _below(text: str, limit: int) -> bool:
    """``awk -v d=TEXT 'BEGIN { exit !(d < LIMIT) }'`` for a text of digits and dots.

    awk compares as numbers when the text is a number and as text when it is not (``1.2.3``).
    """
    if _PLAIN_NUMBER.fullmatch(text.encode("ascii", "replace")):
        return float(text) < limit
    return text < str(limit)


def thin_retry_needed(out_dir: PathLike, *, exit_code: int = 0, engine_args: Sequence[str] = (),
                      genome_size_mb: Union[str, float, int, None] = None,
                      stats_ran: bool = True) -> RetryDecision:
    """Whether the assembly in ``out_dir`` must be tried again with ``-k 21,33,55``.

    The rule of the script, asked once, right after the first engine run:

    * the engine ended with status 0, and
    * the user did not choose the k-mer sizes (no argument that is exactly ``-k`` or
      ``--kmers``; ``-k21,33`` and ``--kmers=21,33`` do not count), and
    * ``contigs.fasta`` holds fewer bases than a fifth of the expected genome, and
    * the last ``k-mer depth`` line of ``assembly.log`` reports less than 2 (no such line
      counts as 99).

    ``genome_size_mb`` is what the user gave (None: 5 Mb). ``stats_ran`` says whether the
    read check printed its statistics lines (``ReadCheck.has_statistics``): when it did
    not, the script has no genome size at this point and uses 5 Mb whatever the user gave.
    ``engine_args`` are the extra arguments the engine was given.
    """
    folder = os.fspath(out_dir)
    genome = genome_size_text(genome_size_mb)
    size = (genome or DEFAULT_GENOME_MB) if stats_ran else DEFAULT_GENOME_MB
    wanted = int(float(size) * 1e6 * RETRY_FRACTION)
    got = _assembled_bases(os.path.join(folder, "contigs.fasta"))
    depth = _kmer_depth(os.path.join(folder, "assembly.log"))
    needed = (exit_code == 0 and not any(arg in ("-k", "--kmers") for arg in engine_args)
              and got < wanted and _below(depth if depth is not None else "99", RETRY_KMER_DEPTH))
    message = ("the assembly holds only %d bp: retrying with a short k ladder (%s) for thin data ..."
               % (got, RETRY_KMERS)) if needed else ""
    return RetryDecision(needed, got, wanted, depth, message)


def _entries(folder: str) -> List[str]:
    """``"$OUT"/* "$OUT"/.[!.]*`` as far as it exists: every name, but none that starts with ".."."""
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [name for name in names if not name.startswith("..") and os.path.exists(os.path.join(folder, name))]


def files_before(out_dir: PathLike) -> FrozenSet[str]:
    """What is in ``out_dir`` before the first engine run. It is the user's: no attempt moves it."""
    return frozenset(_entries(os.fspath(out_dir)))


def _engine_files(folder: str, before: Iterable[str]) -> List[str]:
    kept = frozenset(before) | {"preflight.txt"} | frozenset(ATTEMPT_DIRS)
    return [name for name in _entries(folder) if name not in kept]


def _move_into(source: str, target_dir: str) -> None:
    target = os.path.join(target_dir, os.path.basename(source))
    if os.path.lexists(target):          # left by an earlier attempt; mv would replace it too
        fsutil.remove_tree(target)
    fsutil.replace_file(source, target)


def keep_first_attempt(out_dir: PathLike, name: str = FIRST_ATTEMPT_DIR, before: Iterable[str] = ()) -> str:
    """Move what the engine wrote into the folder ``name`` inside ``out_dir``; return that folder.

    As the script (``stash_attempt``): everything in the output folder goes there except
    ``preflight.txt``, the folders of first attempts and ``before``, what was there before
    the engine ran (:func:`files_before`).
    """
    folder = os.fspath(out_dir)
    keep = os.path.join(folder, name)
    os.makedirs(keep, exist_ok=True)
    for entry in _engine_files(folder, before):
        _move_into(os.path.join(folder, entry), keep)
    return keep


def restore_first_attempt(out_dir: PathLike, name: str = FIRST_ATTEMPT_DIR, before: Iterable[str] = ()) -> str:
    """The second attempt failed: drop what it wrote and put the first one back.

    As the script (``restore_attempt``). The log of the failed attempt is kept beside the
    result as ``<name>.failed.log``; its path is returned ("" when there was no log).
    """
    folder = os.fspath(out_dir)
    keep = os.path.join(folder, name)
    log, aside = os.path.join(folder, "assembly.log"), os.path.join(folder, "retry_failed.log")
    if os.path.isfile(log):
        shutil.copyfile(log, aside)
    for entry in _engine_files(folder, before):
        if entry != "retry_failed.log":
            fsutil.remove_tree(os.path.join(folder, entry))
    for entry in _entries(keep):
        _move_into(os.path.join(keep, entry), folder)
    failed = ""
    if os.path.isfile(aside):
        failed = os.path.join(folder, name + ".failed.log")
        fsutil.replace_file(aside, failed)
    try:
        os.rmdir(keep)
    except OSError:                      # something is left in it: as the script, leave it there
        pass
    return failed


# --------------------------------------------------------------------------- GC coverage bias

@dataclass(frozen=True)
class GcDecision:
    """What :func:`gc_retry_needed` found. Truthy when the library is to be assembled again."""
    needed: bool
    bias: str                            #: the ``gc_bias`` of ``assembly.log``, as text; "" when it has none
    message: str                         #: the line the script prints before it assembles again ("" when not needed)

    def __bool__(self) -> bool:
        return self.needed


def gc_bias(out_dir: PathLike) -> str:
    """The ``gc_bias`` the engine measured, as text; ``""`` when the log does not say.

    The first one on a ``[gc-repeat]`` line counts. Other lines carry figures of the same
    name that are only for the report.
    """
    data = _read(os.path.join(os.fspath(out_dir), "assembly.log"))
    for line in (data or b"").split(b"\n"):
        if line.startswith(b"[gc-repeat]"):
            match = re.search(rb"gc_bias=([0-9.]*)", line)
            if match:
                return match.group(1).decode("ascii")
    return ""


def _at_least(text: str, limit: str) -> bool:
    """``awk -v b=TEXT -v m=LIMIT 'BEGIN { exit !(b >= m) }'`` for a text of digits and dots."""
    if _PLAIN_NUMBER.fullmatch(text.encode("ascii", "replace")):
        return float(text) >= float(limit)
    return text >= limit


def gc_retry_needed(out_dir: PathLike, *, exit_code: int = 0) -> GcDecision:
    """Whether the library must be assembled again with the GC-robust profile.

    To be asked once, after the first assembly and its thin-data retry: the engine ended
    with status 0 and measured a ``gc_bias`` of 1.8 or more, that is, GC-rich sequence was
    read about twice as deeply as the rest.
    """
    bias = gc_bias(out_dir)
    needed = exit_code == 0 and bias != "" and _at_least(bias, GC_BIAS_MIN)
    return GcDecision(needed, bias, "GC coverage bias %sx: assembling again with the GC-robust profile ..." % bias
                      if needed else "")


# --------------------------------------------------------------------------- the attempts, in the script's order

#: What :func:`assemble` calls to run the engine: the arguments to put right after ``-t N``, the
#: variables to add to the profile, and which attempt it is (``"first"``, ``"thin"`` or ``"gc"``).
#: It writes ``assembly.log`` and returns the exit status.
EngineRun = Callable[[Sequence[str], Sequence[Tuple[str, str]], str], int]


@dataclass(frozen=True)
class Attempts:
    """How :func:`assemble` came to its result; :func:`summarise` wants the same facts."""
    exit_code: int = 0                   #: of the assembly that is now in the output folder
    retried: bool = False                #: the result was made with the short ladder for thin data
    thin_failed: bool = False            #: that second attempt failed; the result is the first one
    gc_bias: str = ""                    #: what the engine measured on the first assembly
    gc_retried: bool = False             #: the result was made with the GC-robust profile
    gc_failed: bool = False              #: that second attempt failed; the result is the first one
    runs: int = 1                        #: how often the engine was started

    @property
    def kmer_args(self) -> Tuple[str, ...]:
        """The k-mer arguments the result was made with (none, or the short ladder)."""
        return RETRY_ARGS if self.retried else ()


def assemble(out_dir: PathLike, engine: EngineRun, *, engine_args: Sequence[str] = (),
             genome_size_mb: Union[str, float, int, None] = None, stats_ran: bool = True,
             say: Callable[[str], object] = lambda text: None) -> Attempts:
    """Run the engine, and run it again where the ``tesseract`` command does.

    1. The assembly. 2. When it came out almost empty from very thin data
    (:func:`thin_retry_needed`), once more with the short k ladder. 3. When the library has
    GC coverage bias (:func:`gc_retry_needed`), once more with the GC-robust profile. A
    first attempt is kept in a folder of its own; when a second attempt fails, the first is
    put back and counts.

    ``say(line)`` receives the line the script prints before each second attempt. An
    exception from ``engine`` ends everything at once and leaves the folder as it is.
    """
    folder = os.fspath(out_dir)
    before = files_before(folder)
    status, runs = engine((), (), "first"), 1
    retried = thin_failed = gc_retried = gc_failed = False
    thin = thin_retry_needed(folder, exit_code=status, engine_args=engine_args,
                             genome_size_mb=genome_size_mb, stats_ran=stats_ran)
    if thin:
        say(thin.message)
        keep_first_attempt(folder, FIRST_ATTEMPT_DIR, before)
        status, runs, retried = engine(RETRY_ARGS, (), "thin"), runs + 1, True
        if status != 0:
            restore_first_attempt(folder, FIRST_ATTEMPT_DIR, before)
            status, retried, thin_failed = 0, False, True
    gc = gc_retry_needed(folder, exit_code=status)
    if gc:
        say(gc.message)
        keep_first_attempt(folder, GC_FIRST_ATTEMPT_DIR, before)
        status, runs = engine(RETRY_ARGS if retried else (), GC_PROFILE_ENV, "gc"), runs + 1
        gc_retried = True
        if status != 0:
            restore_first_attempt(folder, GC_FIRST_ATTEMPT_DIR, before)
            status, gc_retried, gc_failed = 0, False, True
    return Attempts(exit_code=status, retried=retried, thin_failed=thin_failed, gc_bias=gc.bias,
                    gc_retried=gc_retried, gc_failed=gc_failed, runs=runs)


# --------------------------------------------------------------------------- organism

def detected_organism(out_dir: PathLike) -> str:
    """The organism the engine called in ``out_dir/report.json``, or ``""``.

    One of the keys of :data:`ORGANISM_GENOME_MB`. As the script: newlines and spaces are
    taken out of the file, and the first ``"call":"<lower-case letters>"`` after the first
    ``"organism_detect":{`` is the call. The script looks only after an engine run that
    ended with status 0; :func:`summarise` applies that condition itself.
    """
    data = _read(os.path.join(os.fspath(out_dir), "report.json"))
    if not data:
        return ""
    flat = data.replace(b"\n", b"").replace(b" ", b"")
    start = flat.find(b'"organism_detect":{')
    if start < 0:
        return ""
    match = re.search(rb'"call":"([a-z]*)"', flat[start:])
    call = match.group(1).decode("ascii") if match else ""
    return call if call in ORGANISM_GENOME_MB else ""


# --------------------------------------------------------------------------- contigs

@dataclass(frozen=True)
class ContigStats:
    """The numbers of ``assembly_stats.tsv``, over every contig written (no length filter).

    Records whose name ends in ``_short`` are pieces of the graph the engine writes behind the
    contigs. They are checked like every record and counted apart.
    """
    contigs: int
    total_length: int
    largest: int
    n50: int
    l50: int
    n90: int
    l90: int
    duplicate_names: int = 0
    empty_records: int = 0
    bad_lines: int = 0           #: sequence lines with a character other than ACGTN (either case)
    short_pieces: int = 0        #: records named ``..._short``; in none of the numbers above
    short_pieces_bp: int = 0

    @property
    def well_formed(self) -> bool:
        return not (self.duplicate_names or self.empty_records or self.bad_lines)

    def rows(self) -> List[Tuple[str, int]]:
        rows = [("contigs", self.contigs), ("total_bp", self.total_length), ("largest", self.largest),
                ("N50", self.n50), ("L50", self.l50), ("N90", self.n90), ("L90", self.l90)]
        if self.short_pieces > 0:
            rows += [("short_pieces", self.short_pieces), ("short_pieces_bp", self.short_pieces_bp)]
        return rows


def contig_statistics(path: PathLike, *, strip_cr: bool = False) -> ContigStats:
    """Count a FASTA file the way the script's awk program does.

    A record is named by the first word of its header. A record whose name is empty (a
    header that is ``>`` alone or ``> text``) and sequence before the first header are not
    counted. N50 and N90 are the first lengths, largest first, at which the running sum
    reaches half and nine tenths of the total (``>=``, in double arithmetic).
    """
    count = total = duplicates = empty = bad = short = short_bp = 0
    lengths: List[int] = []
    seen = set()
    name = b""
    length = 0

    def done() -> None:                  # the record that ends here
        nonlocal count, total, empty, short, short_bp
        if name == b"":
            return
        if length == 0:
            empty += 1
        if name.endswith(b"_short"):
            short += 1
            short_bp += length
            return
        lengths.append(length)
        total += length
        count += 1

    with open(os.fspath(path), "rb") as handle:
        for line in handle:
            if line.endswith(b"\n"):
                line = line[:-1]
            if strip_cr and line.endswith(b"\r"):
                line = line[:-1]
            if line.startswith(b">"):
                done()
                name = re.match(rb"[^ \t]*", line).group(0)[1:]      # awk's $1 without the ">"
                if name in seen:
                    duplicates += 1
                seen.add(name)
                length = 0
                continue
            if _VALID_BASES.search(line):
                bad += 1
            length += len(line)
    done()
    lengths.sort(reverse=True)
    largest = lengths[0] if lengths else 0
    n50 = n90 = l50 = l90 = running = 0
    for index, value in enumerate(lengths, 1):
        running += value
        if not n50 and running >= total * 0.5:
            n50, l50 = value, index
        if not n90 and running >= total * 0.9:
            n90, l90 = value, index
    return ContigStats(count, total, largest, n50, l50, n90, l90, duplicates, empty, bad, short, short_bp)


# --------------------------------------------------------------------------- summarise

@dataclass(frozen=True)
class RunFacts:
    """The numbers behind the check lines, for whoever turns them into sentences for the screen.

    Each is what the line of that check was made from; nothing here is computed differently.
    """
    exit_code: int = 0
    retried: bool = False                        #: the result is the second attempt (k = 21,33,55)
    thin_failed: bool = False                    #: that second attempt failed; the result is the first one
    gc_bias: str = ""                            #: GC coverage bias of the library, as the engine wrote it
    gc_retried: bool = False                     #: assembled again with the GC-robust profile
    gc_failed: bool = False                      #: that second attempt failed; the result is the first one
    second_organism_contigs: int = 0             #: contigs of another organism in ``thin_contigs.fasta``
    second_organism_kb: float = 0.0
    short_only_kb: Optional[float] = None        #: deep sequence that stands only in short pieces; None: no remark
    missing_files: Tuple[str, ...] = ()          #: of contigs.fasta, report.json, assembly_graph.gfa
    scaffold_records: Optional[int] = None       #: None: scaffolds.fasta was not written (no gaps left)
    expected_genome_mb: str = ""                 #: what the size check compared with; "" when it had nothing
    size_warned: bool = False
    report_readable: bool = True
    completeness: str = ""                       #: k-mer completeness of the self-check, as the engine wrote it
    qv: str = ""                                 #: its quality value, as the engine wrote it
    lost_kb: Optional[float] = None              #: high-copy sequence not in the assembly; None: no alarm
    circular: Optional[int] = None               #: replicons written circular; None: the report does not say
    circles_failed: int = 0                      #: circle candidates that failed verification
    spikein_records: int = 0                     #: PhiX records labelled ``_spikein``
    library_verdict: str = ""                    #: pair orientation check: ``pass``, ``outward``, ...; "" when absent


@dataclass(frozen=True)
class Postflight:
    """The result of :func:`summarise`."""
    lines: List[CheckLine]               #: the checks, in order
    fails: int
    warns: int
    text: str                            #: the whole of ``SUMMARY.txt``
    contigs: Optional[ContigStats]       #: None when the folder holds no contigs to count
    facts: RunFacts                      #: the numbers the lines were made from
    organism: str                        #: e.g. ``"ecoli"``; ``""`` when none was called
    organism_name: str                   #: e.g. ``"Escherichia coli"``
    summary_path: str
    stats_path: str                      #: ``""`` when ``assembly_stats.tsv`` was not written

    @property
    def ok(self) -> bool:
        """No check failed (warnings do not count)."""
        return self.fails == 0

    @property
    def data(self) -> bytes:
        return encode_text(self.text)


def _last_line(path: str) -> str:
    """``tail -1`` of a text file, without its line end; ``""`` for a missing or empty file."""
    data = _read(path)
    if not data:
        return ""
    if data.endswith(b"\n"):
        data = data[:-1]
    return _text(data.rsplit(b"\n", 1)[-1])


def _table_value(lines: List[bytes], key: bytes) -> bytes:
    """``awk -F'\\t' '$1==KEY {print $2}'``: every match, one per line."""
    values = []
    for line in lines:
        fields = line.split(b"\t")
        if fields[0] == key:
            values.append(fields[1] if len(fields) > 1 else b"")
    return b"\n".join(values)


def _first(pattern: bytes, text: bytes) -> bytes:
    match = re.search(pattern, text)
    return match.group(1) if match else b""


def summarise(out_dir: PathLike, *, read1: str, read2: str, exit_code: int, engine_version: str = "",
              genome_size_mb: Union[str, float, int, None] = None, engine_args: Sequence[str] = (),
              attempts: Attempts = Attempts(), wording: str = "windows", shown_out: Optional[str] = None,
              preflight_line: Optional[str] = None) -> Postflight:
    """The postflight of ``tesseract`` on the output folder of one engine run.

    Writes ``out_dir/SUMMARY.txt`` and, when there are contigs to count,
    ``out_dir/assembly_stats.tsv``; returns the checks, the counts, the contig statistics
    and the organism the engine called.

    ``read1``, ``read2``
        The read files as they are to be printed (they are not opened).
    ``exit_code``
        How the last engine run ended.
    ``engine_version``
        The engine's own version line (:func:`engine_version_line`).
    ``genome_size_mb``
        What the user gave, or None. Without it the size check uses the genome size of the
        organism the engine called, and is left out when there is none.
    ``engine_args``
        The extra arguments the engine was given (``--no-gfa`` excuses a missing graph).
    ``attempts``
        What :func:`assemble` returned (its ``exit_code`` is not looked at here).
    ``wording``
        ``"upstream"`` or ``"windows"``; see the module text.
    ``shown_out``
        The output folder as it is to be printed, when that is not ``out_dir`` itself.
    ``preflight_line``
        The closing line of the read check. None: the last line of ``out_dir/preflight.txt``.
    """
    if wording not in WORDINGS:
        raise ValueError("wording must be one of %s" % ", ".join(WORDINGS))
    windows = wording == "windows"
    folder = os.fspath(out_dir)
    shown = folder if shown_out is None else shown_out
    genome = genome_size_text(genome_size_mb)
    detected = detected_organism(folder) if exit_code == 0 else ""
    if preflight_line is None:
        preflight_line = _last_line(os.path.join(folder, "preflight.txt"))

    text: List[str] = [
        "TesserACT %s run summary" % TESSERACT_VERSION,
        "  reads    %s + %s" % (read1, read2),
        "  version  tesseract %s, engine %s" % (TESSERACT_VERSION, engine_version),
        _SETTINGS_LINE + (" + GC-robust profile + self-calibration" if attempts.gc_retried else ""),
        "  preflight %s" % preflight_line,
        "[vanilla assembly] %s" % shown,
    ]
    lines: List[CheckLine] = []

    def pf(verdict: str, name: str, message: str) -> None:
        line = CheckLine(verdict, name, message)
        lines.append(line)
        text.append(line.text)

    stats, wrote_stats, facts = _check_folder(pf, folder, shown, exit_code, genome, detected, engine_args, windows)
    facts = replace(facts, retried=attempts.retried, thin_failed=attempts.thin_failed, gc_bias=attempts.gc_bias,
                    gc_retried=attempts.gc_retried, gc_failed=attempts.gc_failed)
    if attempts.gc_bias:
        _check_gc_bias(pf, attempts, windows)
    if attempts.thin_failed:
        pf("WARN", "thin data", _THIN_FAILED)
    if attempts.retried:
        pf("WARN", "thin data", _THIN_DATA)
    if detected:
        if windows:
            text.append("  hint     the reads look like %s" % ORGANISM_NAMES[detected])
        else:
            text.append("  hint     the reads look like %s, which has an organism model. To use it (your choice): "
                        "tesseract models download %s, then rerun with --organism %s" % (detected, detected, detected))
    fails = sum(1 for line in lines if line.verdict == "FAIL")
    warns = sum(1 for line in lines if line.verdict == "WARN")
    text.append("")
    text.append("postflight: %d failed, %d warnings (details above; this text is in %s/SUMMARY.txt)"
                % (fails, warns, shown))

    summary_path = os.path.join(folder, "SUMMARY.txt")
    stats_path = ""
    whole = "".join(line + "\n" for line in text)
    if wrote_stats and stats is not None:
        stats_path = os.path.join(folder, "assembly_stats.tsv")
        write_text_exact(stats_path, "metric\tvalue\n" + "".join("%s\t%d\n" % row for row in stats.rows()))
    write_text_exact(summary_path, whole)
    return Postflight(lines=lines, fails=fails, warns=warns, text=whole, contigs=stats, facts=facts, organism=detected,
                      organism_name=ORGANISM_NAMES.get(detected, ""), summary_path=summary_path,
                      stats_path=stats_path)


def _check_gc_bias(pf, attempts: Attempts, windows: bool) -> None:
    """The ``GC bias`` line, which the script writes whenever the engine measured one."""
    bias = attempts.gc_bias
    if attempts.gc_failed:
        pf("WARN", "GC bias", "%sx, but the GC-robust re-assembly failed (log: attempt1_gc_default.failed.log); this "
                              "result is the first, default-profile assembly" % bias)
    elif attempts.gc_retried:
        pf("OK", "GC bias", _GC_MORE_DEPTH % bias + "assembled again with the GC-robust profile (first attempt in "
                                                    "attempt1_gc_default/)")
    elif _at_least(bias, GC_BIAS_MIN):       # the engine failed after it had measured it
        pf("WARN", "GC bias", _GC_MORE_DEPTH % bias + "unique GC-rich sequence looks repetitive and contigs break "
                                                      "there" + ("" if windows else "; rerun with --gc-robust on"))
    else:
        pf("OK", "GC bias", "%sx: no GC coverage bias to correct" % bias)


def _second_organism(folder: str, windows: bool) -> Optional[Tuple[int, float, str]]:
    """Contigs, kb and message when the engine kept a certain second organism apart; else None."""
    apart = os.path.join(folder, "thin_contigs.fasta")
    if not _non_empty(apart):
        return None
    for line in (_read(os.path.join(folder, "assembly.log")) or b"").split(b"\n"):
        if line.startswith(b"[thin-organism] certain=1 "):
            break
    else:
        return None
    values = {}
    for word in (line[:-1] if windows and line.endswith(b"\r") else line).split()[1:]:
        cells = word.split(b"=")
        values[cells[0]] = cells[1] if len(cells) > 1 else b""
    number = sum(1 for text in (_read(apart) or b"").split(b"\n") if text.startswith(b">"))
    kb = _awk_number(values.get(b"thin_bases", b"")) / 1000
    return number, kb, (
        "%d contigs (%.0f kb) at about %.0fx beside %.0fx are another organism, probably contamination: written to "
        "thin_contigs.fasta, not to contigs.fasta"
        % (number, kb, _awk_number(values.get(b"thin_depth", b"")), _awk_number(values.get(b"main_depth", b""))))


#: The numbers in the two summary lines of the late steps, as the script's ``sed`` takes them.
_MOSAIC_COUNTS = re.compile(rb".* opened=([0-9]*) rewritten=([0-9]*) letters=([0-9]*) .*")
_SECOND_LAYER_COUNTS = re.compile(rb".* joins=([0-9]*) links=([0-9]*) .* renewed=([0-9]*) .*")


def _late_steps(folder: str, windows: bool) -> List[Tuple[str, str]]:
    """What the steps behind the polishing changed, as ``(check, message)``; both are always ``OK``.

    ``one place``: contigs that ran from one place of the genome into another. ``second layer``: contig
    ends that were still open. Each is the last line of that kind in ``assembly.log``. A line that is not
    built as expected is shown as it is, which is what ``sed`` does with it.
    """
    log = (_read(os.path.join(folder, "assembly.log")) or b"").split(b"\n")
    if windows:
        log = [line[:-1] if line.endswith(b"\r") else line for line in log]
    found = []
    mosaic = [line for line in log if line.startswith(b"[mosaic] written ")]
    if mosaic:
        found.append(("one place", _MOSAIC_COUNTS.sub(
            rb"\1 contigs opened where two parts of the genome met; \3 bases in \2 places corrected to their own copy",
            mosaic[-1], count=1)))
    layer = [line for line in log if line.startswith(b"[second-layer] mode=1 ")]
    if layer:
        line = layer[-1]
        if b" idle=" in line:
            text = b"0 joins; not asked: " + line.split(b" idle=", 1)[1]
        elif b" quiet=" in line:
            text = b"0 joins between contig ends that were still open: " + line.split(b" quiet=", 1)[1]
        else:
            text = _SECOND_LAYER_COUNTS.sub(
                rb"\1 joins between contig ends that were still open; \2 neighbours with an estimated distance in "
                rb"scaffolds.fasta, \3 of them known before", line, count=1)
        found.append(("second layer", text))
    return [(name, _text(text)) for name, text in found]


def _graph_in_report(folder: str) -> bool:
    """The engine says that ``report.html`` carries the assembly graph, and the file is there."""
    if not _non_empty(os.path.join(folder, "report.html")):
        return False
    for line in (_read(os.path.join(folder, "assembly.log")) or b"").split(b"\n"):
        if line.startswith(b"[graph-view] status="):
            return b"status=embedded" in line
    return False


def _check_folder(pf, folder: str, shown: str, exit_code: int, genome: Optional[str], detected: str,
                  engine_args: Sequence[str], windows: bool,
                  ) -> Tuple[Optional[ContigStats], bool, RunFacts]:
    """Section 8.2: the checks of the output folder, in the script's order.

    Returns the contig statistics (None when they were not computed), whether
    ``assembly_stats.tsv`` is to be written, and the numbers the lines were made from.
    """
    if exit_code != 0:
        pf("FAIL", "exit status", "%d (see %s)" % (exit_code, shown + "/assembly.log" if windows else shown + ".log"))
        return None, False, RunFacts(exit_code=exit_code)
    pf("OK", "exit status", "0")
    missing = []
    for name in ("contigs.fasta", "report.json", "assembly_graph.gfa"):
        if not _non_empty(os.path.join(folder, name)):
            if name == "assembly_graph.gfa" and "--no-gfa" in engine_args:
                continue
            pf("FAIL", "file", "%s missing or empty" % name)
            missing.append(name)
    facts = RunFacts(missing_files=tuple(missing))
    scaffolds = os.path.join(folder, "scaffolds.fasta")
    if _non_empty(scaffolds):
        data = _read(scaffolds) or b""
        records = sum(1 for line in data.split(b"\n") if b">" in line)
        pf("OK", "scaffolds.fasta", "%d records (scaffolds with N gaps; scaffolds.agp lists them)" % records)
        facts = replace(facts, scaffold_records=records)
    else:
        pf("OK", "scaffolds.fasta",
           "not written: every scaffold join was closed with sequence, contigs.fasta is complete")
    contigs = os.path.join(folder, "contigs.fasta")
    if not _non_empty(contigs):
        return None, False, facts
    st = contig_statistics(contigs, strip_cr=windows)
    if st.well_formed:
        behind = "; behind them %d short graph pieces marked _short (%d bp), not counted" % (
            st.short_pieces, st.short_pieces_bp) if st.short_pieces > 0 else ""
        pf("OK", "contigs.fasta", "%d contigs, %d bp; largest %d; N50 %d (L50 %d); N90 %d (L90 %d)%s"
           % (st.contigs, st.total_length, st.largest, st.n50, st.l50, st.n90, st.l90, behind))
    else:
        pf("FAIL", "contigs.fasta", "malformed: %d duplicate names, %d empty records, %d lines with non-ACGTN "
                                    "characters" % (st.duplicate_names, st.empty_records, st.bad_lines))
    other = _second_organism(folder, windows)
    if other is not None:
        pf("WARN", "second organism", other[2])
        facts = replace(facts, second_organism_contigs=other[0], second_organism_kb=other[1])
    expected = genome or ORGANISM_GENOME_MB.get(detected, "")
    if expected and st.total_length > 0:
        ratio = st.total_length / (float(expected) * 1e6)
        facts = replace(facts, expected_genome_mb=expected)
        if ratio < SIZE_LOW or ratio > SIZE_HIGH:
            pf("WARN", "size", "total %.2f Mb vs ~%s Mb expected: contamination, a mixed sample, or the wrong "
                               "genome size" % (st.total_length / 1e6, expected))
            facts = replace(facts, size_warned=True)
    report = (_read(os.path.join(folder, "report.json")) or b"").replace(b"\n", b"")
    if b'"version"' not in report:
        pf("FAIL", "report.json", "unreadable")
        facts = replace(facts, report_readable=False)
    self_check = False
    table = os.path.join(folder, "p2_self_qa.tsv")
    if _non_empty(table):
        rows = (_read(table) or b"").split(b"\n")
        if windows:
            rows = [row[:-1] if row.endswith(b"\r") else row for row in rows]
        completeness, qv = _table_value(rows, b"completeness"), _table_value(rows, b"qv_read0")
        alarm, lost = _table_value(rows, b"lost_replicon_alarm"), _table_value(rows, b"missing_bp_est_gt10x")
        pieces = _table_value(rows, b"short_only_bp_est_gt10x")
        self_check = True
        facts = replace(facts, completeness=_text(completeness), qv=_text(qv))
        if alarm == b"1":
            pf("WARN", "self-check",
               "k-mer completeness %s, QV %s; about %.1f kb of sequence seen in the reads at >10x genome depth is "
               "not in the assembly (a small high-copy plasmid, rRNA or IS copies); see p2_self_qa.missing_hi.tsv"
               % (_text(completeness), _text(qv), _awk_number(lost) / 1000))
            facts = replace(facts, lost_kb=_awk_number(lost) / 1000)
        elif _WHOLE_NUMBER.fullmatch(pieces) and int(pieces) >= SHORT_PIECES_MIN:
            pf("WARN", "self-check",
               "k-mer completeness %s, QV %s; nothing is missing, but about %.1f kb of sequence at >10x genome depth "
               "stands only in pieces under 500 bases: copies of a repeat, or a small plasmid that did not assemble"
               % (_text(completeness), _text(qv), int(pieces) / 1000))
            facts = replace(facts, short_only_kb=int(pieces) / 1000)
        else:
            pf("OK", "self-check", "k-mer completeness %s, QV %s; no high-copy sequence lost"
               % (_text(completeness), _text(qv)))
    circular = _first(rb'"written_circular": *([0-9]*)', report)
    linear = _first(rb'"written_linear": *([0-9]*)', report)
    if circular:
        pf("OK", "circles", "%s replicons written circular (read-verified join), %s circle candidates failed "
                            "verification and were written linear" % (_text(circular), _text(linear or b"0")))
        facts = replace(facts, circular=int(circular), circles_failed=int(linear or b"0"))
    for name, message in _late_steps(folder, windows):
        pf("OK", name, message)
    spike = _first(rb'"spikein": *([0-9]*)', report)
    if spike and int(spike) > 0:
        pf("WARN", "spike-in", "%s PhiX record(s) labelled _spikein: remove them before submission" % _text(spike))
        facts = replace(facts, spikein_records=int(spike))
    guard = b"\n".join(re.findall(rb'"r2": *\{[^}]*"verdict": *"([a-z]*)"', report))
    if guard and guard != b"pass":
        pf("WARN", "library", "pair orientation check '%s': not a standard FR library; pair-based joins were "
                              "disabled" % _text(guard))
    facts = replace(facts, library_verdict=_text(guard))
    if windows:
        pf("OK", "map-back", _MAP_BACK["windows"] + (_MAP_BACK_COVERED if self_check else ""))
    else:
        pf("OK", "map-back", _MAP_BACK["upstream"])
    if _graph_in_report(folder):
        pf("OK", "graph picture", "in report.html, drawn by the browser")
    return st, True, facts
