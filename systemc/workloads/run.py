"""Build, run and check an RV64IM image. No host code handles guest computation."""
import argparse
import bz2
import os
from pathlib import Path
import subprocess

os.chdir(Path(__file__).resolve().parents[1])
os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("program", choices=("bzip2", "io", "429.mcf"))
parser.add_argument("--spec-root", default=os.getenv("SPEC2006_ROOT"))
parser.add_argument("--input", type=Path, help="custom bzip2 input instead of the 4 KiB sample")
parser.add_argument("--ram-mib", type=int)
parser.add_argument("--dcache-mib", type=int, default=4)
parser.add_argument("--dc-latency", type=int, default=8)
parser.add_argument("--ysyx-icache", action="store_true")
parser.add_argument("--max", type=int, default=5_000_000_000)
args = parser.parse_args()
mcf = args.program == "429.mcf"
ram = args.ram_mib if args.ram_mib is not None else (512 if mcf else 64)
if not 2 <= ram <= 2047:
    parser.error("use 2..2047 MiB to leave space for the stack within medany range")
if args.input and args.program != "bzip2":
    parser.error("--input only applies to bzip2")
if mcf:
    if not args.spec_root:
        parser.error("set SPEC2006_ROOT to your licensed CPU2006 installation")
    bench = Path(args.spec_root).resolve() / "benchspec/CPU2006/429.mcf"
    src = bench / "src"
    data = bench / "data/test"
    files = sorted(src.glob("*.c"))
    if not files or not (data / "input/inp.in").is_file():
        parser.error(f"missing 429.mcf src/*.c or data/test/input/inp.in under {bench}")

root = Path("build/workloads")
tag = "ysyx" if args.ysyx_icache else "pipeline"
out = root / f"{args.program}-{tag}-d{args.dcache_mib}-t{args.dc_latency}"
out.mkdir(parents=True, exist_ok=True)
subprocess.run(["bash", "workloads/deps.sh", args.program], check=True)
if mcf:
    payload = (data / "input/inp.in").read_bytes()
    sources = ["-fcommon", "-DSPEC_CPU", "-DSPEC_CPU_LP64", "-DSPEC_CPU_LINUX", "-I", src, *files]
elif args.program == "bzip2":
    lib = root / "bzip2-1.0.8"
    payload = args.input.read_bytes() if args.input else (lib / "README").read_bytes()[:4096]
    names = ("bzlib", "blocksort", "huffman", "crctable", "randtable", "compress", "decompress")
    sources = ["-DBZ_NO_STDIO", f"-DINPUT_SIZE={len(payload)}", "-I", lib,
               "workloads/bzip_smoke.c", *(lib / (name+".c") for name in names)]
else:
    payload = b"4\n10000000000 -7 10 4\n"
    sources = ["workloads/io_smoke.c"]
if not payload or len(payload) >= (ram-1) << 20:
    parser.error("empty input or insufficient guest RAM")
(out / "inp.in").write_bytes(payload)
subprocess.run(["bash", "workloads/build.sh", out, str(ram), *sources], check=True)

icache = ["--ysyx-icache"] if args.ysyx_icache else ["--cache", "--lines", "2048"]
cmd = ["build/rv64imsc", out / "run.bin", *icache, "--memory", "dram", "--ram-mib", str(ram),
       "--dcache-mib", str(args.dcache_mib), "--dc-latency", str(args.dc_latency),
       "--max", str(args.max)]
print(" ".join(map(str, cmd)), flush=True)
result = subprocess.run(cmd, stdout=subprocess.PIPE)
uart, _, report = result.stdout.removesuffix(b"\n").rpartition(b"\n")
(out / "stats.txt").write_bytes(report + b"\n")
print(report.decode(errors="replace"))
result.check_returncode()
console, output = bytearray(), bytearray()
i = 0
while i < len(uart):
    if uart[i] == 255:
        if uart[i:i+2] != b"\xff\x01" or i+2 >= len(uart):
            raise SystemExit("invalid output framing")
        output.append(uart[i+2])
        i += 3
    else:
        console.append(uart[i])
        i += 1
(out / "stdout.txt").write_bytes(console)
(out / ("mcf.out" if mcf else "result.bin")).write_bytes(output)
if mcf:
    checked = 0
    for name, actual in (("inp.out", console), ("mcf.out", output)):
        expected = data / "output" / name
        if expected.exists():
            if actual != expected.read_bytes():
                raise SystemExit(f"{name} differs from test reference, inspect {out}")
            checked += 1
    if not checked:
        raise SystemExit("program exited but no known reference output was available for validation")
    print(f"429.mcf test matched {checked} reference file(s). Unofficial bare-metal run.")
elif args.program == "bzip2":
    if output != bz2.compress(payload, compresslevel=1):
        raise SystemExit("compressed output differs from host bzip2")
    print(f"PASS upstream bzip2, {len(payload)} -> {len(output)} -> {len(payload)} bytes, bit exact")
elif output != b"10000000032\n" or console != b"items 4\n":
    raise SystemExit(f"file I/O mismatch in {out}")
else:
    print("PASS guest file input, heap, formatted 64-bit I/O and UART")
