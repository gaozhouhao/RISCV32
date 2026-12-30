"""Check the actual mapped datapath and group D pins for per-stage STA.

Each Python integer is one wire across many independent input vectors.
Every flop also increases that wire's cycle tag. An unequal tag at any
combinational cell would mix operands issued in different cycles.
"""
import json
import random
import sys
from collections import defaultdict
from pathlib import Path


def inputs():
    rand = random.Random(0xB007)
    mask = (1 << 64) - 1
    edge = [0, 1, 2, 3, mask, mask-1, mask//2, 1 << 63, (1 << 63)+1,
            0x5555555555555555, 0xaaaaaaaaaaaaaaaa]
    pairs = [(a, b) for a in edge for b in edge]
    pairs += [(rand.getrandbits(64), 1 << b) for b in range(64)]
    pairs += [(rand.getrandbits(64), rand.getrandbits(64)) for _ in range(1024)]
    for a, b in pairs:
        for sa in (0, 1):
            for sb in (0, 1):
                x = a - ((sa & (a >> 63)) << 64)
                y = b - ((sb & (b >> 63)) << 64)
                yield dict(a=a, b=b, sa=sa, sb=sb, product=(x*y) % (1 << 128))


def sums(width):
    """Long carries, wraparound and independent operand pairs."""
    mask = (1 << width)-1
    rng = random.Random(0xADD)
    for i in range(width+1):
        run = (1 << i)-1
        for a, b in [(run, 1), (1, run), (run, mask), (run, run)]:
            yield dict(a=a, b=b, product=(a+b) & mask)
    for _ in range(4096):
        a, b = rng.getrandbits(width), rng.getrandbits(width)
        yield dict(a=a, b=b, product=(a+b) & mask)


def cell_logic(model, pins):
    # Yosys has translated Liberty functions into basic Boolean cells.
    vals = {"0": 0, "1": -1}
    drivers = {c["connections"]["Y"][0]: c for c in model["cells"].values()}
    ports = model["ports"]
    for name, val in pins.items():
        vals[ports[name]["bits"][0]] = val

    def get(bit):
        if bit in vals:
            return vals[bit]
        c = drivers[bit]
        a = get(c["connections"]["A"][0])
        op = c["type"]
        if op == "$_NOT_":
            return ~a
        b = get(c["connections"]["B"][0])
        if op == "$_AND_":
            return a & b
        if op == "$_OR_":
            return a | b
        if op == "$_XOR_":
            return a ^ b
        raise ValueError(op)

    return {p: get(v["bits"][0]) for p, v in ports.items() if v["direction"] == "output"}


def main(latency):
    lib = json.loads((Path(__file__).resolve().parent / "build/cells.json").read_text())["modules"]
    modules = json.loads(Path("parsed.json").read_text())["modules"]
    if "adder" in modules:
        dut = modules["adder"]
        patterns = list(sums(len(dut["ports"]["a"]["bits"])))
        operation = "sums"
    else:
        dut = modules["booth"]
        patterns = list(inputs())
        operation = "products"
    mask = (1 << len(patterns))-1
    values = {"0": (0, None), "1": (-1, None)}
    drivers, expected = {}, {}
    groups = defaultdict(list)
    for port in patterns[0]:
        for i, bit in enumerate(dut["ports"][port]["bits"]):
            word = sum(((v[port] >> i) & 1) << j for j, v in enumerate(patterns))
            if port == "product":
                expected[bit] = word
            else:
                values[bit] = word, 0
    for name, cell in dut["cells"].items():
        model = lib[cell["type"]]
        for p, bits in cell["connections"].items():
            if model["ports"][p]["direction"] == "output":
                drivers[bits[0]] = name

    def signal(bit):
        if bit in values:
            return values[bit]
        name = drivers[bit]
        c = dut["cells"][name]
        kind = c["type"]
        pins = c["connections"]
        if kind in ("DFF_X1", "DFF_X2"):
            assert pins["CK"] == dut["ports"]["clk"]["bits"]
            d, stage = signal(pins["D"][0])
            groups[stage].append(name + "/D")
            stage += 1
            out = {"Q": d, "QN": ~d}
        else:
            lookup = lib[kind]
            args = {p: signal(pin[0]) for p, pin in pins.items()
                    if lookup["ports"][p]["direction"] == "input"}
            tags = {tag for _, tag in args.values() if tag is not None}
            assert len(tags) == 1, (name, tags)
            stage = tags.pop()
            out = cell_logic(lookup, {k: v for k, (v, _) in args.items()})
        for p, v in out.items():
            if p in pins:
                values[pins[p][0]] = v, stage
        return values[bit]

    for bit, ref in expected.items():
        got, tag = signal(bit)
        assert tag == latency+1, (bit, tag, latency)
        diff = (got ^ ref) & mask
        if diff:
            raise ValueError(f"bad output bit {bit}, vector {patterns[diff.bit_length()-1]}")
    assert sum(map(len, groups.values())) == sum(
        c["type"] in ("DFF_X1", "DFF_X2") for c in dut["cells"].values())
    with open("stages.tcl", "w") as f:
        for i in range(1, latency+1):
            f.write("report_checks -path_delay max -from [all_registers -output_pins] "
                    "-to [get_pins {" + " ".join(groups[i]) + "}] "
                    "-fields {capacitance slew input_pin net} -no_line_splits "
                    f"-digits 5 > stage{i}.rpt\n")
    print(f"PASS {len(patterns)} {operation}, latency {latency}, "
          f"DFFs per boundary {[len(groups[i]) for i in range(latency+1)]}")


if __name__ == "__main__":
    main(int(sys.argv[1]))
