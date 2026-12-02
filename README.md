# nextpnr-autotune

Choose nextpnr-himbaechel (Xilinx 7-series) options for one design within a time budget, then place and route with them.

The openXC7/nextpnr series from [#252](https://github.com/openXC7/nextpnr/pull/252) adds placers, legalisers, carry and
route-through options and a router join rule. Almost all of them are off unless asked for, and which ones help depends on
the design:
- the static placer routes dense Sonata builds that HeAP does not;
- the carry options help carry-heavy logic but cost a DSP design;
- the join rule gains Fmax where the route converges.

This tool spends a few minutes at startup finding out which options pay off for the design in hand.

## Build

```
cmake -S . -B build && make -C build
```

The tool is a single C++17 file with no dependencies beyond POSIX (posix_spawn and process groups). Linux and macOS work;
Windows would need CreateProcess and job objects.

The same source is the `autotune` built-in of [synthgui](https://github.com/jrrk2/synthgui) (`synthgui --tool autotune`).
`tools/` here mirrors synthgui's layout so the files can be copied either way unchanged.

## Use

```
nextpnr-autotune [--budget S] [--jobs N] [--cores C] [--dir D] [--margin F] [--dry-run] -- NEXTPNR ARGS...
```

`NEXTPNR ARGS` is your normal place-and-route command, for example
`nextpnr-himbaechel --chipdb ... --device ... -o xdc=... --json top.json -o fasm=top.fasm --router router2`.

| Option | Default | Meaning |
|---|---|---|
| `--budget S` | 300 | Seconds for the analysis, before the final run |
| `--jobs N` | 4 | Probes run at a time |
| `--cores C` | all | Cores the probes share between them |
| `--dir D` | the `--write` file's directory, else `.` | Where `autotune/` goes: every probe's log, plus `autotune.json` with the features, probes and choice |
| `--margin F` | 0.02 | How much an option must beat the plain run by to be kept (about one seed's noise) |
| `--dry-run` | | Print the chosen options instead of running the final place and route |

Any option your command already sets is left as it is. If the tuned run fails, your command is run exactly as given.

## How it decides

1. **What the binary offers.** Its placers come from `--help`, and its uarch options and their defaults from `-o help`.
2. **The design.**
   - From the `--json` netlist: cell counts, carry chains and fanout.
   - From a `--pack-only` run: utilisation.
   - The design is classed as dense (LUT above 60% or BRAM above 70%) and/or carry-heavy.
3. **Wave 1: placers.** The candidate setups run in parallel with `--no-route`:
   - HeAP;
   - static with the window legaliser and dp+sa refinement;
   - on dense designs only, also HeAP with congestion spreading (timing weight 60) and static with dp only.

   Each is scored by its post-placement estimate. A probe that crashed is never chosen. On a sparse design, a HeAP
   that hasn't finished is kept, not replaced by a faster placer, as long as it reached its main loop. One that didn't
   get through a single iteration (vc707-heavyhash4: one iteration takes about 130 s there) is replaced by HeAP with
   congestion spreading and beta 0.7, which converges in a few iterations.
4. **Wave 2: options.** On the best placer, each option that acts before routing is flipped from its default, one per
   run. When placement takes under 5% of the budget, these probes are routed, so options whose effect only shows after
   routing are measured too.
5. **Route-stage options by rule**, since a placement can't judge the router. The join rule is on unless it was measured.

The command then runs once more, whole, with the chosen options, and its output is passed through.

## Results

Corpus: the openXC7 demos-gate designs plus the stretch SoCs, built with one nextpnr-himbaechel binary (the #252 series)
and the same chipdbs for both columns.
- **Baseline** is each design's flags from the demos gate.
- **Autotune** is the same command with those tuning flags removed, then a 300 s budget (4 probes sharing 16 cores) and a
  final run with `--threads 8`.
- Fmax is the worst routed clock, the system clock on the SoCs.

| Design | Baseline MHz | Autotune MHz | Change | Chosen |
|---|---|---|---|---|
| vc707-johnson, hp-diffio, idelay, multibufg, carry, bram, mmcm | | same | 0 | HeAP |
| vc707-dsp | 746.83 | 809.06 | +8.3% | HeAP, `ff-routethru=off` |
| arty-blinky | 402.74 | 459.35 | +14.1% | static dp+sa |
| vc707-litex-linux | 127.91 | 132.03 | +3.2% | HeAP, join rule |
| vc707-litex-linux-smp | 122.87 | 127.29 | +3.6% | HeAP, join rule |
| vc707-litex-linux-1gb | 115.77 | 120.19 | +3.8% | HeAP, join rule |
| vc707-ocaml | 64.79 | 66.83 | +3.1% | HeAP, join rule |
| vc707-litex-rocket | 46.46 | 47.42 | +2.1% | HeAP, join rule |
| vc707-cdc6000 | 52.42 | 58.40 | +11.4% | HeAP, join rule |
| sonata-photoframe | 37.79 | 43.41 | +14.9% | static dp+sa, join rule |
| sonata-linux | 62.46 | 72.85 | +16.6% | static dp+sa, join rule (531 s against 1308 s) |
| vc707-litex-romlinux | 94.52 | 94.65 | +0.1% | HeAP with spreading, timing weight 60, join rule (the static placer asserts on it) |
| vc707-heavyhash4 | 107.05 | 114.86 | +7.3% | HeAP with spreading, beta 0.7, join rule (plain HeAP stalls) |

No design got worse.

**Caveats:**
- These are single runs, and seed noise on the SoCs is 3–7 MHz, so the 2–4% HeAP gains are within one seed.
- The SoC runs take about the budget longer than the baseline. sonata-linux is the exception: the static placer more
  than halves its time.

`bench/corpus.py` is the script that produced the table. Set the paths at its top, or their environment variables.

## Licence

GPL-3.0, as synthgui.
