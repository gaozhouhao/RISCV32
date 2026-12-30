"""Generate paired 3-stage Booth designs or registered binary adders."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from generate import emit, prefix_add


def sparse(tag, a, b, bits, hc):
    # Han-Carlson does a Kogge-Stone scan on adjacent pairs. Brent-Kung
    # reduces and then distributes prefixes. Each level reads the prior one.
    p = [f"{tag}p0[{i}]" for i in range(bits)]
    g = [f"{tag}g0[{i}]" for i in range(bits)]
    print(f"wire [{bits-1}:0] {tag}p0 = {a} ^ {b};")
    print(f"wire [{bits-1}:0] {tag}g0 = {a} & {b};")
    depth = (bits-1).bit_length()
    if hc:
        layers = [(1, 1, 2)]
        layers += [(1 << k, (1 << k)+1, 2) for k in range(1, depth)]
        layers.append((1, 2, 2))
    else:
        layers = [(d, 2*d-1, 2*d) for d in [1 << k for k in range(depth)]]
        layers += [(d, 3*d-1, 2*d) for d in [1 << k for k in reversed(range(depth-1))]]
    for level, (span, start, step) in enumerate(layers, 1):
        oldp, oldg = p.copy(), g.copy()
        for i in range(start, bits, step):
            p[i], g[i] = f"{tag}p{level}_{i}", f"{tag}g{level}_{i}"
            print(f"wire {p[i]} = {oldp[i]} & {oldp[i-span]};")
            print(f"wire {g[i]} = {oldg[i]} | ({oldp[i]} & {oldg[i-span]});")
    carries = ", ".join(g[-2::-1])
    print(f"wire [{bits-1}:0] {tag} = {tag}p0 ^ {{{carries}, 1'b0}};")


def adder(topology):
    if topology == "ks":
        return prefix_add
    if topology not in ("hc", "bk"):
        raise ValueError(topology)
    return lambda *args: sparse(*args, hc=topology == "hc")


def design(case):
    kind, *networks = case.split("-")
    if kind in ("m4", "m8"):
        radix = int(kind[1])
        cuts = [1, 7] if radix == 4 else [0, 6]
        emit(radix, cuts, True, triple=adder(networks[0]), final=adder(networks[-1]))
    elif kind in ("a64", "a128"):
        bits = int(kind[1:])
        print(f"""module adder(input clk, input [{bits-1}:0] a,b,
             output reg [{bits-1}:0] product);
reg [{bits-1}:0] x,y;
always @(posedge clk) begin
    x <= a;
    y <= b;
end""")
        adder(networks[0])("total", "x", "y", bits)
        print("always @(posedge clk) product <= total;\nendmodule")
    else:
        raise ValueError(case)


if __name__ == "__main__":
    design(sys.argv[1])
