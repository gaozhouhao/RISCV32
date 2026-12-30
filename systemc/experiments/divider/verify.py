"""Simulate the mapped DFFs and Liberty functions across many input lanes."""
import json
import sys
from pathlib import Path

from vectors import patterns, reference

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "booth"))
from check import cell_logic


def simulator():
    lib = json.loads(Path("../cells.json").read_text())["modules"]
    dut = json.loads(Path("parsed.json").read_text())["modules"]["divider"]
    ports = {p: v["bits"] for p, v in dut["ports"].items()}
    values = {"0": 0, "1": -1}
    flops, drivers, order = [], {}, []
    for c in dut["cells"].values():
        pins = {p: x[0] for p, x in c["connections"].items()}
        if c["type"] == "DFF_X1":
            assert pins["CK"] == ports["clk"][0]
            flops.append((pins["D"], pins["Q"], pins["QN"]))
            values[pins["Q"]], values[pins["QN"]] = 0, -1
        else:
            model = lib[c["type"]]
            ins = {p: b for p, b in pins.items() if model["ports"][p]["direction"] == "input"}
            outs = {p: b for p, b in pins.items() if p not in ins}
            for b in outs.values():
                drivers[b] = (model, ins, outs)

    def schedule(b):
        if b in drivers:
            model, ins, outs = drivers[b]
            for dest in outs.values():
                del drivers[dest]
            for src in ins.values():
                schedule(src)
            order.append((model, ins, outs))

    for b in list(drivers):
        schedule(b)

    def clock(inputs):
        for name, words in inputs.items():
            values.update(zip(ports[name], words, strict=True))
        for model, ins, outs in order:
            result = cell_logic(model, {p: values[b] for p, b in ins.items()})
            for name, dest in outs.items():
                values[dest] = result[name]
        # Read outputs immediately BEFORE this rising edge.
        outputs = {p: [values[b] for b in ports[p]]
                   for p in ("ready", "valid", "quotient", "remainder")}
        data = [values[d] for d, _, _ in flops]
        for (_, q, qn), val in zip(flops, data):
            values[q], values[qn] = val, ~val
        return outputs

    return clock, len(flops)


def pack(seq, widths):
    return [[sum(((v >> i) & 1) << lane for lane, v in enumerate(col))
             for i in range(width)] for col, width in zip(zip(*seq), widths, strict=True)]


def check(case):
    clock, dffs = simulator()
    vec = list(patterns())
    mask = (1 << len(vec))-1
    refs = [reference(case, *v) for v in vec]
    requests = pack(vec, [64, 64, 1, 1])
    results = pack([r[:2] for r in refs], [64, 64])
    due = {}
    for lane, (_, _, latency) in enumerate(refs):
        due[latency] = due.get(latency, 0) | (1 << lane)

    def drive(operands, start, reset=0):
        return clock(dict(zip(("dividend", "divisor", "word_op", "signed_op"), operands),
                          start=[start], reset=[reset], clk=[0]))

    def compare(signal, actual, expected, lanes):
        for i, (x, y) in enumerate(zip(actual, expected, strict=True)):
            mismatch = (x ^ y) & lanes
            if mismatch:
                j = mismatch.bit_length()-1
                raise ValueError(f"{case} edge {t}, {signal}[{i}], input {vec[j]}, ref {refs[j]}")

    # First abort an in-flight operation with a synchronous reset.
    drive(requests, 0, -1)
    drive(requests, -1)
    drive(requests, 0)
    drive(requests, -1, -1)
    # While busy, present a different operation. It must be accepted exactly
    # when the first result retires. All lanes then execute the same DIVUW.
    second = (100, 7, 1, 0)
    second_ref = reference(case, *second)
    def broadcast(v, widths):
        return [[-bit for bit in word] for word in pack([v], widths)]
    again = broadcast(second, [64, 64, 1, 1])
    next_results = broadcast(second_ref[:2], [64, 64])
    delay = second_ref[2]
    issued = finished = 0
    for t in range(max(due)+delay+4):
        out = drive(requests if t == 0 else again, ~issued)
        issued |= due.get(t, 0)
        finished |= due.get(t-delay, 0)
        compare("ready", out["ready"], [-1 if t == 0 else due.get(t, 0) | finished], mask)
        first, last = due.get(t-1, 0), due.get(t-delay-1, 0)
        compare("valid", out["valid"], [first | last], mask)
        for p, a, b in zip(("quotient", "remainder"), results, next_results):
            compare(p, out[p], a, first)
            compare(p, out[p], b, last)

    report = dict(dffs=dffs, lanes=len(vec), latencies=sorted(due),
                  example=reference(case, 100, 7, 0, 0)[2])
    for word, key in enumerate(("rv64", "word")):
        report[key] = sorted({r[2] for v, r in zip(vec, refs) if v[2] == word})
    Path("check.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS {case} {len(vec)} pairs of requests, {dffs} DFFs, max {max(due)} cycles")


if __name__ == "__main__":
    check(Path.cwd().name)
