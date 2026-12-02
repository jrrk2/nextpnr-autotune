#!/usr/bin/env python3
# corpus.py LANE [design ...]: LANE baseline (the demos gate's own command and flags) or autotune (the same command
# without its tuning flags, through the autotune tool). One design at a time, in the manifest's order; results appended
# to results-LANE.tsv. Same binary and chipdbs for both lanes.
import os, re, subprocess, sys, time

AT = os.path.dirname(os.path.abspath(__file__))
CORPUS = f"{AT}/corpus"
# Set these for your machine (environment variables of the same name override them):
#   NEXTPNR_SRC  an openXC7/nextpnr checkout (its xilinx examples hold the XDCs)
#   NEXTPNR_BIN  the build directory: nextpnr-himbaechel and share/himbaechel/xilinx/chipdb-*.bin
#   DESIGNS      a directory of the demos gate's synthesised netlists (<design>.json); missing ones are read from corpus/
#   TUNE         the nextpnr-autotune binary
E = os.environ.get
EX = f"{E('NEXTPNR_SRC', AT + '/nextpnr')}/himbaechel/uarch/xilinx/examples"
AB = E("DESIGNS", CORPUS)
NPNR = f"{E('NEXTPNR_BIN', AT + '/nextpnr/build')}/nextpnr-himbaechel"
DB = {d: f"{E('NEXTPNR_BIN', AT + '/nextpnr/build')}/share/himbaechel/xilinx/chipdb-{d}.bin" for d in ("xc7vx485t", "xc7a50t")}
TUNE = E("TUNE", f"{AT}/../build/nextpnr-autotune")
THREADS = "8"
GATE_DEFAULT = "--placer-heap-timingweight 60"
V = "xc7vx485tffg1761-2"

# name, part, die, netlist, xdc, the gate's pnr_flags (None: the gate-wide default)
M = []
for n in ["vc707-johnson", "vc707-hp-diffio", "vc707-idelay", "vc707-multibufg", "vc707-carry", "vc707-bram", "vc707-mmcm",
          "vc707-dsp"]:
    j = f"{AB}/{n}.json" if os.path.exists(f"{AB}/{n}.json") else f"{CORPUS}/{n}.json"
    M.append((n, V, "xc7vx485t", j, f"{EX}/{n}/top.xdc", None))
M.append(("arty-blinky", "xc7a35tcsg324-1", "xc7a50t", f"{AB}/arty-blinky.json", f"{EX}/arty-a35/arty.xdc", None))
M += [
    ("vc707-litex-linux", V, "xc7vx485t", f"{CORPUS}/vc707-litex-linux.json", f"{EX}/vc707-litex-linux/xilinx_vc707.xdc", None),
    ("vc707-litex-linux-smp", V, "xc7vx485t", f"{CORPUS}/vc707-litex-linux-smp.json", f"{EX}/vc707-litex-linux-smp/xilinx_vc707.xdc", None),
    ("vc707-litex-linux-1gb", V, "xc7vx485t", f"{CORPUS}/vc707-litex-linux-1gb.json", f"{EX}/vc707-litex-linux-1gb/xilinx_vc707.xdc",
     "--placer-heap-timingweight 100"),
    ("vc707-ocaml", V, "xc7vx485t", f"{CORPUS}/vc707-ocaml.json", f"{EX}/vc707-ocaml/vc707_ethmin_vm.xdc", None),
    ("vc707-litex-romlinux", V, "xc7vx485t", f"{CORPUS}/vc707-litex-romlinux.json", f"{EX}/vc707-litex-romlinux/xilinx_vc707.xdc",
     f"--placer-heap-timingweight 100 --placer-heap-congestion-spread -o delay-matrix={EX}/vc707-litex-romlinux/delay-matrix-xc7vx485t.txt"),
    ("sonata-photoframe", "xc7a50tcsg324-1", "xc7a50t", f"{CORPUS}/legend64_sonata.json", f"{EX}/sonata-photoframe/legend64_sonata.xdc",
     "--threads 4 --placer static -o static-legaliser=window -o static-refine=dp --seed 2"),
    ("vc707-litex-rocket", V, "xc7vx485t", f"{CORPUS}/vc707-litex-rocket.json", f"{EX}/vc707-litex-rocket/xilinx_vc707.xdc", None),
    ("vc707-cdc6000", V, "xc7vx485t", f"{CORPUS}/vc707-cdc6000.json", f"{EX}/vc707-cdc6000/vc707_cdc_sb.xdc",
     "--placer-heap-timingweight 60 --placer-heap-congestion-spread --tmg-ripup"),
    ("sonata-linux", "xc7a50tcsg324-2", "xc7a50t", f"{CORPUS}/sonata-linux.json", f"{EX}/sonata-linux/sonata.xdc",
     "--placer-heap-timingweight 60 --placer-heap-congestion-spread --freq 25"),
    ("vc707-heavyhash4", V, "xc7vx485t", f"{CORPUS}/vc707-heavyhash4.json", f"{EX}/vc707-heavyhash4/vc707_heavyhash4.xdc",
     "--placer-heap-beta 0.7 --placer-heap-congestion-spread -o replicate=off"),
]

# what the tuner decides: taken out of the gate's flags for the autotune lane (the rest, --freq and -o delay-matrix, stay)
def untuned(flags):
    w = flags.split()
    out, i = [], 0
    while i < len(w):
        a = w[i]
        if a in ("--placer", "--seed", "--threads") or a.startswith("--placer-heap-") and a not in ("--placer-heap-congestion-spread",):
            i += 2
            continue
        if a in ("--placer-heap-congestion-spread", "--tmg-ripup"):
            i += 1
            continue
        if a == "-o" and i + 1 < len(w) and re.match(r"(static-|replicate=|join-rule=|carry-|ff-routethru=|sparse-refine=)", w[i + 1]):
            i += 2
            continue
        out.append(a)
        i += 1
    return out


def fmax(log):
    last = {}
    for line in open(log, errors="replace"):
        m = re.search(r"Max frequency for clock\s+'([^']+)': ([\d.]+) MHz \((PASS|FAIL) at ([\d.]+) MHz\)", line)
        if m:
            last[m.group(1)] = (float(m.group(2)), float(m.group(4)))
    return last


def main():
    lane = sys.argv[1]
    only = set(sys.argv[2:])
    res = f"{AT}/results-{lane}.tsv"
    for name, part, die, json_, xdc, flags in M:
        if only and name not in only:
            continue
        d = f"{AT}/runs/{lane}/{name}"
        os.makedirs(d, exist_ok=True)
        base = [NPNR, "--chipdb", DB[die], "--device", part, "-o", f"xdc={xdc}", "--json", json_, "-o", f"fasm={d}/out.fasm",
                "-o", f"placement={d}/placement.json", "--router", "router2", "--timing-allow-fail", "-o", "hold-fix"]
        gate = (flags if flags is not None else GATE_DEFAULT).split()
        if lane == "baseline":
            cmd = base + gate + (["--threads", THREADS] if "--threads" not in gate else [])
        else:
            cmd = [TUNE, "--budget", "300", "--jobs", "4", "--cores", "16", "--dir", d, "--"] + base + untuned(" ".join(gate)) + ["--threads", THREADS]
        with open(f"{d}/cmd.txt", "w") as f:
            f.write(" ".join(cmd) + "\n")
        t0 = time.time()
        with open(f"{d}/run.log", "w") as log:
            rc = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT)
        secs = time.time() - t0
        fm = fmax(f"{d}/run.log")
        worst = min((v[0] / v[1], k) for k, v in fm.items()) if fm else (0, "-")
        chosen = ""
        if lane == "autotune":
            for line in open(f"{d}/run.log", errors="replace"):
                if line.startswith("autotune: chose "):
                    chosen = line[len("autotune: chose "):].strip()
        clocks = "; ".join(f"{k} {v[0]:.2f}/{v[1]:.0f}" for k, v in sorted(fm.items()))
        with open(res, "a") as f:
            f.write(f"{name}\t{rc}\t{secs:.0f}\t{worst[0]:.4f}\t{clocks}\t{chosen}\n")
        print(f"{lane} {name} rc={rc} {secs:.0f}s worst={worst[0]:.3f} {clocks} {chosen}", flush=True)


if __name__ == "__main__":
    main()
