"""Verify each hit pipeline before and after mapping, with no hit gaps."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from random import Random
import os
import subprocess

MASK = (1 << 64)-1


def vectors(kib, ways):
    rng = Random(45)
    sets = kib*16//ways
    ref = {}
    dirty = [0]*sets
    vec = []

    def address(s, way, slot):
        return 0x80000000 + ((way+1)*sets+s)*64 + slot*8

    def emit(op=0, a=0, f=3, data=0, install=0, valid=True):
        key = a//8
        index = (a//64) % sets
        expected = valid and op < 2
        hit = expected and key in ref
        value = 0
        if valid and op == 3:
            dirty[index] = 0
            for w in range(ways):
                for n in range(8):
                    ref.pop(address(index, w, n)//8, None)
        if valid and op == 2:
            ref[key] = data
            dirty[index] &= ~install
        if hit:
            width = 8 << (f & 3)
            shift = (a % 8)*8
            mask = (1 << width)-1
            if op == 1:
                ref[key] = (ref[key] & ~(mask << shift)) | ((data & mask) << shift)
                dirty[index] |= 1 << (((a-0x80000000)//64)//sets-1)
            else:
                value = (ref[key] >> shift) & mask
                if f < 4 and value >> (width-1):
                    value |= MASK ^ mask
        bits = ((valid << 191) | (op << 189) | (a << 157) | (f << 154) | (data << 90) |
                (install << 82) | (expected << 81) | (hit << 80) | (dirty[index] << 72) | value)
        vec.append(f"{bits:048x}")
        return hit

    for s in range(sets):
        emit(3, address(s, 0, 0))
    for s in range(sets):
        for w in range(ways):
            for n in range(8):
                emit(2, address(s, w, n), 3, rng.getrandbits(64), 1 << w)
    for _ in range(3):
        emit(valid=False)

    # 8192 uninterrupted hits: reads, writes, store -> same-word load,
    # then random widths/ways. The first three runs target one set/way.
    fixed = address(sets-1, ways-1, 7)
    for _ in range(1024):
        assert emit(0, fixed)
    for i in range(1024):
        assert emit(1, fixed + (i % 8), 0, rng.getrandbits(64))
    for _ in range(1024):
        f = rng.randrange(4)
        pos = rng.randrange(8) & -(1 << f)
        assert emit(1, fixed + pos, f, rng.getrandbits(64))
        assert emit(0, fixed)
    for _ in range(4096):
        a = address(rng.randrange(sets), rng.randrange(ways), rng.randrange(8))
        op = rng.randrange(2)
        f = rng.randrange(4 if op else 7)
        a += rng.randrange(8) & -(1 << (f & 3))
        assert emit(op, a, f, rng.getrandbits(64))

    # Miss identification, non-mutating store miss, bubbles and invalidation.
    for _ in range(64):
        a = address(sets-1, ways+1, 7)
        assert not emit(1, a, 3, rng.getrandbits(64))
        assert not emit(0, a)
        assert emit(0, fixed)
        emit(valid=False)
    for _ in range(3):
        emit(valid=False)
    emit(3, fixed)
    assert not emit(0, fixed)
    for _ in range(3):
        emit(valid=False)
    return vec


def check(case):
    kib, ways = case
    path = Path(f"build/{kib}k{ways}")
    v = vectors(kib, ways)
    (path/"vectors.hex").write_text("\n".join(v)+"\n")
    compile_cmd = ["iverilog", "-g2012", "-s", "tb", "-DPREDECODE",
                   f"-DWAYS={ways}", f"-DLENGTH={len(v)}", "rams.v", "../../testbench.sv"]
    if "IVL_DIR" in os.environ:
        compile_cmd += ["-B", os.environ["IVL_DIR"]]
    for mode, files in [("rtl", ["hit.v"]), ("gate", ["../cells.v", "gates.v"])]:
        subprocess.run([*compile_cmd, "-o", mode, *files], cwd=path, check=True)
        result = subprocess.check_output(["vvp", mode], cwd=path, text=True)
        assert "PASS" in result
        (path/(mode+".log")).write_text(result)
        print(path.name, mode, result.strip(), flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as workers:
        list(workers.map(check, [(n,w) for n in (16,32,64) for w in (2,4,8)]))
