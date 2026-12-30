"""Compare simulated RTL and mapped reads against independent stream vectors."""
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from random import Random

from sweep import ROOT, LIB, cases, directory


def fold(x, w):
    value = 0
    for i in range(x.bit_length()):
        if x & (1 << i):
            value ^= 1 << (i % w)
    return value


def vectors(k, late, lp):
    rng = Random(817)
    width = (k*128).bit_length()-1
    pending, redirects, covered = [], None, set()
    corrected = used = 0
    valid, pc, h = True, 0, 0
    for cycle in range(2048):
        seed = cycle % 47 == 0
        if seed:
            pc, h, valid = rng.getrandbits(30), rng.getrandbits(32), True
            pending, redirects = [], None
        kind = rng.randrange(7)  # tag miss, JAL, conditional
        target = (pc-rng.randint(1,4)) % (1 << 30) if kind < 5 else rng.getrandbits(30)
        backward = target < pc
        hit, jump = kind != 0, kind == 1
        btb = (int(backward)<<53) | (1<<52) | (int(jump)<<51) | (((pc>>9) ^ int(not hit))<<30) | target
        base = rng.getrandbits(32)
        fast = (base >> (2*(pc % 16)+1)) & 1
        chosen, provider, reads = fast, 0, []
        for i, bits in enumerate((4,8,16,32)):
            history = h % (1 << bits)
            index = (pc ^ (pc >> width) ^ fold(history,width)) % (128*k)
            tag = ((pc >> width) ^ (pc >> 2) ^ fold(history,8) ^ (2*fold(history,7))) % 256
            match = rng.randrange(3) == 0
            data = (1<<13) | ((tag ^ int(not match))<<5) | rng.getrandbits(5)
            if match:
                provider = i+1
                chosen = (data >> 4) & 1
            if k == 1:
                reads.extend([index, data])
            else:
                reads.extend([index//2, data << (14*(index % 2))])
        confidence = rng.randrange(4)
        count = rng.choice([4,5])
        loop = (1<<43) | (confidence<<40) | (((pc>>6) % 65536)<<24) | (count<<12) | 5
        if lp and backward and confidence == 3 and pc not in pending:
            chosen = int(count != 5)
            used += 1
        take = hit and (jump or (fast if late else chosen))
        yield ' '.join(f"{int(v):x}" for v in [seed,pc,h,valid,take,provider,btb,base,loop,*reads])
        pending = [pc if valid else None]+pending[:2]
        if not valid:
            pc, h, valid = *redirects, True
            continue
        covered.add(provider)
        seq = (pc+1) % (1<<30)
        if hit and not jump:
            h = 2*h % (1<<32)
            if late and chosen != fast:
                redirects = (target if chosen else seq, h+chosen)
                valid = False
                corrected += 1
            h += take
        pc = target if take else seq
    assert covered == set(range(5)) and bool(corrected) == bool(late) and bool(used) == bool(lp)


def verify(case):
    k, late, loop, _ = case
    dest = directory(case)
    vec = list(vectors(k, late, loop))
    (dest/"vectors.txt").write_text("\n".join(vec)+"\n")
    cmd = ["iverilog", "-g2012", "-s", "tb", f"-DTOP={k.bit_length()+7}",
           f"-DLENGTH={len(vec)}", "rams.v", "../../testbench.sv"]
    if loop:
        cmd.append("-DLP")
    if "IVL_DIR" in os.environ:
        cmd += ["-B", os.environ["IVL_DIR"]]
    for mode, files in [("rtl", ["path.v"]), ("gate", ["../cells.v","gates.v"])]:
        with (dest/f"{mode}.log").open("w") as out:
            for call in ([*cmd, "-o", mode, *files], ["vvp",mode]):
                subprocess.run(call, cwd=dest, stdout=out, stderr=subprocess.STDOUT, check=True)
        assert f"PASS {len(vec)} clocks" in (dest/f"{mode}.log").read_text()
    print(dest.name, 'PASS RTL + gate', flush=True)


if __name__ == "__main__":
    os.chdir(ROOT)
    subprocess.run(["yosys","-Q","-p",f"read_liberty -ignore_miss_func {LIB}; write_verilog -noattr build/cells.v"],
                   stdout=subprocess.DEVNULL, check=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(verify, cases))
