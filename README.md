# TesserACT-Win

**Trim and assemble bacterial genomes on Windows.** Add your read files, press Start, get
assemblies.

No installation, no command line, no Linux, no internet connection after the download.

*Author: Giovanni Lorenzin, IOWA-BioTech*

TesserACT-Win is a window around two programs, built here as native Windows programs:

- [TesserACT](https://github.com/iowa69/TesserACT), a de novo assembler for bacterial
  isolates sequenced with paired-end Illumina reads;
- scepter, a read trimmer.

It does on Windows what `scepter` followed by `tesseract` does on Ubuntu, for as many
samples as you give it, one after another.

---

## Download

### [⬇ Download TesserACT-Win for Windows](https://github.com/iowa69/TesserACT-Win/releases/latest/download/TesserACT-Win-win64-portable.zip)

This link always gives the newest finished version. Beta versions, older versions and
checksums are on the [releases page](https://github.com/iowa69/TesserACT-Win/releases).

The program has the version number of the TesserACT inside it: TesserACT-Win 1.9.2 runs TesserACT
1.9.2. **1.9.2 is a stable version**; it replaces 0.2.0. (Up to 0.2.0 the program had numbers of its
own.) [What is new in 1.9.2](docs/releases/1.9.2.md)

1. **Extract the whole zip** (right-click, *Extract All...*). Do not start the program
   from inside the zip.
2. Open the `TesserACT-Win` folder and double-click **`TesserACT-Win.exe`**.

Nothing is installed, nothing is written to the registry and no administrator password
is needed. The folder can live anywhere, including a USB stick.

> **Windows will say "Windows protected your PC".**
> Click **More info**, then **Run anyway**.
>
> This is Windows SmartScreen. It is not a virus warning. TesserACT-Win is **not
> code-signed**, so SmartScreen has never seen the file before and says so. We will never
> ask you to switch SmartScreen or your antivirus off.
>
> Every release publishes `SHA256SUMS.txt`, so you can confirm that the file you
> downloaded is exactly the file that was built. In PowerShell:
>
> ```powershell
> Get-FileHash .\TesserACT-Win-<version>-win64-portable.zip -Algorithm SHA256
> ```

**Requirements:** Windows 10 or 11, 64-bit. About 4 GB of free memory for an assembly.

---

## Four steps

*Screenshots taken on Windows by the automated build, with made-up sample names.*

### 1. Samples

![The Samples page: a list of samples with their read files, and the results folder](docs/img/1-samples.png)

Add files, add a folder, or drag them onto the list. Each sample needs two files: Read 1
and Read 2. The program pairs them by name (`_R1`/`_R2`, `_1`/`_2`, and Illumina's
`_S1_L001_R1_001`), joins the lanes of a sample that was sequenced over several, and
tells you at once about any file it cannot use and why.

For each sample, tick **Trim**, **Assemble** or both; **Select all** and **Deselect all** set a whole
column at once. Each sample's results are named after its read files; type another name under
**Output name** (or press **Change name...**), for example `experiment_1` instead of a barcode.

The results go to an `assemblies` folder inside the program's own folder unless you choose
another. Every sample gets its own folder there, and the page shows how much space the run
needs against what is free.

New here? **Try the example** runs a small made-up isolate through the whole program in
about a minute.

### 2. Trimming (optional)

![The Trimming page with the standard options](docs/img/2-trimming.png)

The standard removes only what does not belong to the genome: leftover adapters, and the
false runs of G that NextSeq and NovaSeq machines can add at the end of a read.

Trimming by quality (low-quality ends, poor reads, very short reads) is off. In our tests on
ten samples it changed little: one assembly became slightly better, two slightly worse. Tick
these options if you want to try them on unusually poor reads.

Each option explains itself when you rest the mouse on it. Untick **Trim** on a sample to
assemble its reads as they are, which is what the `tesseract` command on Linux does.

### 3. Assembly (optional)

![The Assembly page](docs/img/3-assembly.png)

The standard settings are those of the `tesseract` command on Linux, the final polishing
included, and suit most bacterial isolates. Say the genome size if you know it, or leave out
very short contigs. Assembly mode, scaffolding, polishing and the number of processor threads
are under **More options**.

### 4. Start

Press **Start** on any of the first three pages: it starts at once. Samples are trimmed
and assembled one at a time, each using every processor thread. You can lock the screen
and leave it.

![The Run page while a sample is being assembled](docs/img/4-run.png)

**Stop** asks first, and tells you what would be lost:

![The Stop question: keep running, stop after this sample, or stop now](docs/img/5-stop.png)

If a sample already has an assembly in the results folder, the program asks whether to
**skip** it or **overwrite** it. An old result is replaced only when its new one is ready:

![The question about samples that are already assembled: skip or overwrite](docs/img/6-overwrite.png)

When the run has finished, the page says what happened to every sample, with the reason
and the next step for any that failed:

![The Run page after the run: counts, where the results are, and the reason for each failure](docs/img/7-finished.png)

After a stop, a crash or a restart of Windows, **Continue** picks the run up where it
was. Finished samples are never done twice.

---

## What you get

In the results folder:

| | |
| :-- | :-- |
| `run_summary.html` | **Start here.** Every sample, what happened, and links. Needs no internet. |
| `run_summary.tsv` | The same as a table for other software. |
| `assemblies\` | One FASTA file per sample, named after the sample. |
| `<sample>\assembly\` | Everything TesserACT writes: `contigs.fasta`, `SUMMARY.txt`, `report.html` (the results, then a picture of the assembly graph, drawn by your web browser), `assembly_graph.gfa` (for Bandage), `assembly_stats.tsv` and more. `base_certainty.tsv` lists the bases in doubt, `thin_contigs.fasta` the contigs of a second, much thinner organism; both are there only when there is something to list. |
| `<sample>\trimming\` | The trimmed reads and the trimming report. |

Behind the contigs, `contigs.fasta` can hold short pieces of repeats, marked `_short`, so that a
search for a gene or a plasmid type finds them. They are not counted as contigs.

When the reads are thin, or their coverage depends strongly on the GC content, TesserACT assembles
the sample a second time with other settings and keeps the better assembly. `SUMMARY.txt` says so;
the first attempt stays in a folder beside it.

The contents of `<sample>\assembly\` are what `tesseract -o` writes on Ubuntu.
[TesserACT's README](https://github.com/iowa69/TesserACT#the-output) explains each file.

---

## The same assembly as on Linux

TesserACT-Win does not re-implement the assembler. It compiles TesserACT's own source,
unmodified, for Windows, and adds what Windows needs in separate files.

Every build of this program is made in public by
[GitHub Actions](https://github.com/iowa69/TesserACT-Win/actions), and a release is only
published if, in that same run:

- TesserACT's own test suite and scepter's own test suites pass on the Windows build;
- for a fixed set of reads, the Windows engines write **byte-identical** contigs, graphs
  and trimmed reads to the Linux engines;
- the checks and the summary this program writes (`preflight.txt`, `SUMMARY.txt`,
  `assembly_stats.tsv`) agree with the Ubuntu `tesseract` command on a library of good
  and deliberately broken read sets;
- the finished program, started from a folder with spaces and accents in its name,
  trims and assembles the example from end to end.

## What it does not do

- It runs TesserACT **without organism models** (the "vanilla" assembly). Models are a
  feature of TesserACT on Linux and macOS.
- It does not map reads back to the assembly (that needs `bwa` or `minimap2`);
  `SUMMARY.txt` says so. TesserACT's k-mer self-check, which is included, covers
  completeness.
- Paired-end Illumina reads only: no single-end, interleaved or long reads.
- It is research software, not a diagnostic device.

---

## For developers

```
engines/tesseract/upstream/   TesserACT, pinned and never edited
engines/scepter/upstream/     scepter, pinned and never edited
engines/win/                  what Windows needs: compatibility layers and build recipes
tesseract_win/                the program (Python, standard library only)
tests/                        tests, including outputs captured from the real tesseract script
packaging/                    PyInstaller recipe and the files that ship in the zip
```

Build the engines: `python engines/build.py --target linux` (or `windows`, with GCC from
MSYS2 UCRT64). Run the tests: `python -m pytest`. Run from source: `python -m tesseract_win`.

**A new TesserACT release** is brought in with one command; see
[`engines/UPDATING.md`](engines/UPDATING.md). The build fails, and shows where, if the
new release changed something the Windows version depends on.

## Author

Giovanni Lorenzin, IOWA-BioTech, is the only author of TesserACT-Win, of TesserACT and of scepter.

## Licence and citation

MIT licence, see [`LICENSE`](LICENSE). Third-party notices: [`NOTICE`](NOTICE).

If you use assemblies made with this program, please cite TesserACT as described in
[its repository](https://github.com/iowa69/TesserACT).
