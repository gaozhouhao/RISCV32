"""Generate trial subtractors and divisor multiples for an iterative divider."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "booth"))
from balance.design import adder


def subtract(prefix, tag, a, b, width):
    # The low pair of 1s supplies carry-in, the top bit is no-borrow.
    print(f"wire [{width+1}:0] {tag}a = {{1'b0, {a}, 1'b1}};")
    print(f"wire [{width+1}:0] {tag}b = {{1'b0, ~{b}, 1'b1}};")
    prefix(tag, tag+"a", tag+"b", width+2)


def multiples(k, prefix):
    # Even multiples are shifts. For odd multiples a single addition or
    # subtraction is sufficient, except 11D and 13D which use a CSA first.
    w = 64 + k
    print(f"wire [{w-1}:0] d = {{{k}'b0, mb}};")
    for i in range(1, 1 << k):
        if i % 2 == 0:
            print(f"wire [{w-1}:0] m{i} = m{i//2} << 1;")
            continue
        if i == 1:
            source = "d"
        elif i in (7, 15):
            print(f"wire [{w-1}:0] high{i} = d << {i.bit_length()};")
            subtract(prefix, f"odd{i}", f"high{i}", "d", w)
            source = f"odd{i}[{w}:1]"
        else:
            terms = [f"(d << {j})" for j in range(4) if i & (1 << j)]
            if len(terms) == 2:
                s, c = terms
            else:
                a, b, t = terms
                s = f"{a} ^ {b} ^ {t}"
                c = f"(({a}&{b}) | (({a}^{b})&{t})) << 1"
            print(f"wire [{w-1}:0] sum{i} = {s}, carry{i} = {c};")
            prefix(f"odd{i}", f"sum{i}", f"carry{i}", w)
            source = f"odd{i}"
        print(f"reg [{w-1}:0] m{i};")
        print(f"always @(posedge clk) if (state == PLAN) m{i} <= {source};")


def iteration(k, prefix, serial):
    if serial:
        print("wire [64:0] a0 = {rem, stream[PAD-1]};")
        for i in range(2):
            subtract(prefix, f"sub{i}", f"a{i}", "m1[64:0]", 65)
            print(f"wire take{i} = sub{i}[66];")
            print(f"wire [63:0] r{i} = take{i} ? sub{i}[64:1] : a{i}[63:0];")
            if i == 0:
                print("wire [64:0] a1 = {r0, stream[PAD-2]};")
        print("wire [1:0] digit = {take0, take1};\nwire [63:0] next_rem = r1;")
        return
    w, radix = 64+k, 1 << k
    print(f"wire [{w-1}:0] trial = {{rem, stream[PAD-1 -: K]}};")
    print("wire fit0 = 1'b1;\nwire [63:0] residue0 = trial[63:0];")
    for i in range(1, radix):
        subtract(prefix, f"diff{i}", "trial", f"m{i}", w)
        print(f"wire fit{i} = diff{i}[{w+1}];")
        print(f"wire [63:0] residue{i} = diff{i}[64:1];")
    print(f"wire fit{radix} = 1'b0;")
    for i in range(radix):
        print(f"wire sel{i} = fit{i} & ~fit{i+1};")
    print("wire [K-1:0] digit = " + " | ".join(
        f"({{{k}{{sel{i}}}}} & {k}'d{i})" for i in range(1, radix)) + ";")
    print("wire [63:0] next_rem = " + " |\n    ".join(
        f"({{64{{sel{i}}}}} & residue{i})" for i in range(radix)) + ";")


def normalize(k):
    # idxa and idxb are zero-based indices of the most significant nonzero
    # radix digits. Encode the two pieces of the alignment shift directly.
    n = (64+k-1)//k
    for arg in "ab":
        for i in range(n):
            lo, hi = i*k, min(64, (i+1)*k)
            higher = f" & ~(|m{arg}[63:{hi}])" if hi < 64 else ""
            print(f"wire h{arg}{i} = (|m{arg}[{hi-1}:{lo}]){higher};")
        for what in ("idx", "shift"):
            def value(i):
                if what == "idx":
                    return i
                return ((n-i-1) if arg == "a" else i)*k
            print(f"wire [6:0] {what}{arg} = " + " |\n    ".join(
                f"({{7{{h{arg}{i}}}}} & 7'd{value(i)})" for i in range(n)) + ";")
    print("reg [6:0] ia, ib;")
    print("always @(posedge clk) begin ia <= idxa; ib <= idxb; end")
    print("wire [6:0] rounds = ia - ib + 7'd1;")
    print("wire [6:0] align_by = shifta + shiftb;")


def generate(case):
    radix, mode, network = case.split("-")
    serial = radix == "s4"
    k = {"r2": 1, "s4": 2, "r4": 2, "r8": 3, "r16": 4}[radix]
    assert mode in ("fixed", "skip")
    prefix = adder(network)
    source = (ROOT/"divider.v.in").read_text()
    start, end = source.split("// GENERATED DATAPATH")
    print(start.replace("@K@", str(k)).replace("@SKIP@", str(int(mode == "skip"))))
    multiples(1 if serial else k, prefix)
    iteration(k, prefix, serial)
    if mode == "skip":
        normalize(k)
    else:
        print(f"wire [6:0] rounds = w ? 7'd{(32+k-1)//k} : 7'd{(64+k-1)//k};")
        print("wire [6:0] align_by = 0;")
    print(end)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("case")
    generate(parser.parse_args().case)
