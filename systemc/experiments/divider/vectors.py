"""Reference RV64M operation and deterministic test inputs."""
import random

MASK = (1 << 64) - 1


def reference(case, a, b, word, signed):
    shape, mode, _ = case.split("-")
    k = int(shape[1:]).bit_length() - 1
    width = 32 if word else 64

    def narrow(x, sign):
        x %= 1 << width
        return x - (1 << width) if sign and x >= (1 << (width-1)) else x

    a, b = narrow(a, signed), narrow(b, signed)
    if b == 0:
        q, r = -1, a
    else:
        q = abs(a) // abs(b)
        if (a < 0) != (b < 0):
            q = -q
        r = a - q*b

    # Acceptance is edge zero. W results are sign extended even for DIVUW/REMUW.
    if abs(b) <= 1 or abs(a) < abs(b):
        latency = 3
    elif mode == "fixed":
        latency = 3 + (width+k-1)//k
    else:
        latency = 5 + (abs(a).bit_length()-1)//k - (abs(b).bit_length()-1)//k
    return narrow(q, True) & MASK, narrow(r, True) & MASK, latency


def patterns(random_count=1024):
    rng = random.Random(0xD1A)
    for word in (0, 1):
        width = 32 if word else 64
        signbit = 1 << (width-1)
        for signed in (0, 1):
            edge = [0, 1, -1, 2, -2, 3, 7, -7, signbit, signbit+1, signbit-1,
                    0xaaaaaaaaaaaaaaaa, 0x5555555555555555]
            pairs = [(a, b) for a in edge for b in edge]
            pairs += [(100, 7), (-100, 7), (-100, -7), (100, -7), (MASK, 10)]
            for i in range(width):
                pairs.extend([(signbit, 1 << i), (1 << i, 3), ((1 << i)-1, 2)])
            for _ in range(random_count):
                a = rng.getrandbits(width)
                b = rng.getrandbits(rng.randint(1, width))
                pairs.append((a, -b if rng.getrandbits(1) and signed else b))
            for a, b in pairs:
                if word:
                    a = (rng.getrandbits(32) << 32) | (a & 0xffffffff)
                    b = (rng.getrandbits(32) << 32) | (b & 0xffffffff)
                yield a & MASK, b & MASK, word, signed


if __name__ == "__main__":
    for v in patterns():
        print(*v, reference("r4-skip-hc", *v)[2], reference("r8-skip-hc", *v)[2])
