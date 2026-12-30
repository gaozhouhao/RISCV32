"""Build isolated hit paths, including controls and a mask fanout comparison."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import subprocess
from generate import generate


def run(case):
    kib, ways, variant = case
    dest = Path(f"build/{kib}k{ways}{variant}")
    generate(kib, ways, dest)
    env = dict(os.environ)
    env.update(ABC_FLAGS="", FLAGS="-DPREDECODE")
    if variant:
        env["ABC_FLAGS"] = "-script ../../../booth/prefix.abc"
    if variant in ("_raw", "_buf"):
        env["FLAGS"] = "-DBARREL"
    with (dest/"run.log").open("w") as log:
        for cmd in (["bash", "../../synth.sh"],
                    ["bash", "../../analyze.sh"]+(["--raw"] if variant == "_raw" else [])):
            subprocess.run(cmd, cwd=dest, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
    print(dest.name, "done", flush=True)


if __name__ == "__main__":
    configs = [(k, a, "") for k in (16,32,64) for a in (2,4,8)]
    configs += [(32, 8, v) for v in ("_raw", "_buf", "_decode")]
    with ThreadPoolExecutor(max_workers=3) as executor:
        list(executor.map(run, configs))
