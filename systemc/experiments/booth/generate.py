"""Emit a registered RV64 Booth multiplier with explicit Dadda layer cuts."""
import argparse
import sys


def prefix_add(tag, a, b, bits):
    """Kogge-Stone network, no carry in, drop carry out."""
    bus = f"wire [{bits-1}:0]"
    base = f"{tag}p0"
    print(f"{bus} {base} = {a} ^ {b};")
    print(f"{bus} {tag}g0 = {a} & {b};")
    depth = (bits-1).bit_length()
    for level in range(depth):
        span = 1 << level
        p, g = f"{tag}p{level}", f"{tag}g{level}"
        print(f"{bus} {tag}g{level+1} = {g} | ({p} & ({g} << {span}));")
        if level+1 < depth:
            print(f"{bus} {tag}p{level+1} = {p} & " +
                  f"{{{p}[{bits-span-1}:0], {span}'b" + "1"*span + "};")
    print(f"{bus} {tag} = {base} ^ ({tag}g{depth} << 1);")


def emit(radix, cuts, prefix, *, triple=prefix_add, final=prefix_add):
    # A is sign- or zero-extended. B gets a guard bit so unsigned operands
    # with bit 63 set receive the high correction in the last Booth window.
    k = {4: 2, 8: 3}[radix]
    groups = (65 + k - 1) // k
    width = 64 + k  # includes sign and room for the largest selected multiple
    print("""module booth(input clk, input [63:0] a, b, input sa, sb,
             output reg [127:0] product);
reg [63:0] x, y;
reg sx, sy;
always @(posedge clk) begin
    x <= a;
    y <= b;
    sx <= sa;
    sy <= sb;
end""")
    print(f"wire [{width-1}:0] x1 = {{{{{k}{{sx & x[63]}}}}, x}};")
    print(f"wire [{width-1}:0] x2 = x1 << 1;")
    if radix == 8:
        if prefix:
            triple("x3", "x2", "x1", 67)
        else:
            print("wire [66:0] x3 = x2 + x1;")
        print("wire [66:0] x4 = x1 << 2;")
    print(f"wire [{groups*k}:0] rec = {{{{{groups*k-64}{{sy & y[63]}}}}, y, 1'b0}};")
    cols = [[] for _ in range(128)]
    correction = 0
    for i in range(groups):
        offset = k * i
        print(f"wire [{k}:0] win{i} = rec[{offset+k}:{offset}];")
        print(f"wire neg{i} = win{i}[{k}];")
        terms = []
        for m in range(1, radix // 2 + 1):
            codes = []
            for window in range(radix * 2):
                digit = (window & 1) + ((window >> 1) & (radix//2-1))
                if window & radix:
                    digit -= radix // 2
                if abs(digit) == m:
                    codes.append(f"(win{i} == {k+1}'d{window})")
            print(f"wire sel{i}_{m} = " + " | ".join(codes) + ";")
            terms.append(f"({{{width}{{sel{i}_{m}}}}} & x{m})")
        # Inverting the entire selected word plus a 1 at its LSB negates
        # the multiple. This also handles the all-ones (-0) Booth window.
        print(f"wire [{width-1}:0] pp{i} = (" + " | ".join(terms)
              + f") ^ {{{width}{{neg{i}}}}};")
        cols[offset].append(f"neg{i}")
        for j in range(min(width, 128-offset)):
            bit = f"pp{i}[{j}]"
            if j == width-1:
                # Flip sign bit and subtract its weight as a shared constant.
                bit = "~" + bit
                correction -= 1 << (offset+j)
            cols[offset+j].append(bit)
    for j, col in enumerate(cols):
        if (correction >> j) & 1:
            col.append("1'b1")

    heights = [2]
    while heights[-1] < max(map(len, cols)):
        heights.append(heights[-1] * 3 // 2)
    targets = heights[-2::-1]
    print(f"Radix-{radix}, {groups} rows, Dadda targets {targets}, cuts {cuts}",
          file=sys.stderr)
    if not set(cuts) <= set(range(len(targets)+1)):
        raise ValueError("cut must be after PP (0) or a Dadda layer")
    for layer in range(len(targets)+1):
        if layer in cuts:
            # Register the whole live bit heap, including bypassed columns.
            stage = cuts.index(layer)+1
            wires = [w for col in cols for w in col]
            print(f"reg [{len(wires)-1}:0] pipe{stage};")
            print(f"always @(posedge clk) pipe{stage} <= {{"
                  + ", ".join(reversed(wires)) + "};")
            indices = iter(range(len(wires)))
            cols = [[f"pipe{stage}[{next(indices)}]" for _ in col] for col in cols]
        if layer == len(targets):
            break
        nxt = [[] for _ in range(128)]
        for j, col in enumerate(cols):
            # Never consume the carry from a compressor in the same layer.
            excess = len(nxt[j]) + len(col) - targets[layer]
            while excess > 0:
                n = 3 if excess >= 2 else 2
                bits = col[:n]
                del col[:n]
                a, b = bits[:2]
                tag = f"l{layer}_{j}_{len(nxt[j])}"
                half = f"({a} ^ {b})"
                s = f"{half} ^ {bits[2]}" if n == 3 else half
                carry = f"({a} & {b})"
                if n == 3:
                    carry += f" | ({half} & {bits[2]})"
                print(f"wire s{tag} = {s};")
                nxt[j].append(f"s{tag}")
                if j < 127:
                    print(f"wire c{tag} = {carry};")
                    nxt[j+1].append(f"c{tag}")
                excess -= n-1
            nxt[j].extend(col)
            assert len(nxt[j]) <= targets[layer]
        cols = nxt
    for i in range(2):
        bits = [c[i] if len(c) > i else "1'b0" for c in reversed(cols)]
        print(f"wire [127:0] row{i} = {{" + ", ".join(bits) + "};")
    if prefix:
        final("total", "row0", "row1", 128)
        print("always @(posedge clk) product <= total;")
    else:
        print("always @(posedge clk) product <= row0 + row1;")
    print("endmodule")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("radix", type=int, choices=(4, 8))
    parser.add_argument("cuts", type=int, nargs="*")
    parser.add_argument("--prefix", action="store_true")
    args = parser.parse_args()
    if args.cuts != sorted(set(args.cuts)):
        parser.error("cuts must be strictly increasing")
    emit(args.radix, args.cuts, args.prefix)
