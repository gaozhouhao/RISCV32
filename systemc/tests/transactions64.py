"""Check the doubleword access order and the single commit per LD/SD."""
import csv
import sys


def check(condition, message):
    if not condition:
        raise SystemExit(f"Invalid RV64 bus trace: {message}")


with open(sys.argv[1], newline="") as stream:
    rows = [{k: int(v) for k, v in row.items()} for row in csv.DictReader(stream)]

# wide64.S writes one doubleword, then reads it with LD, LW and LWU.
aw = [r for r in rows if r["aw"]]
w = [r for r in rows if r["w"]]
b = [r for r in rows if r["b"]]
ar = [r for r in rows if r["ar"] and r["grant"] == 1]
data = [r for r in rows if r["r"] and r["owner"] == 1]
check(len(aw) == len(w) == len(b) == 2, "SD transaction count")
check(len(ar) == len(data) == 4, "LD/LW/LWU transaction count")
base = aw[0]["awaddr"]
check(base % 8 == 0, "unaligned scratch")
for i, value in enumerate([0xfedcba98, 0x81234567]):
    check(aw[i]["awaddr"] == base + 4*i and aw[i]["awsize"] == 2, "SD address")
    check(w[i]["data"] == value and w[i]["mask"] == 15, "SD payload")
    check(aw[i]["cycle"] < w[i]["cycle"] < b[i]["cycle"], "split handshake")
    check(ar[i]["araddr"] == base + 4*i and ar[i]["arsize"] == 2, "LD address")
    check(data[i]["rdata"] == value, "LD payload")
    check(all(r["second_word"] == i for r in (aw[i], w[i], b[i], ar[i], data[i])),
          "wrong word selected")

sd = [r for r in rows if r["commit"] and (r["inst"] & 0x707f) == 0x3023]
ld = [r for r in rows if r["commit"] and (r["inst"] & 0x707f) == 0x3003]
check(len(sd) == len(ld) == 1, "SD/LD commit count")
check(b[1]["cycle"] < sd[0]["cycle"] < ar[0]["cycle"], "SD commit order")
check(data[1]["cycle"] < ld[0]["cycle"] and ld[0]["wdata"] == 0x81234567fedcba98,
      "LD commit order or result")
print("PASS doubleword bus transfers and commit order")
