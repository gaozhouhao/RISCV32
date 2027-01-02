"""Independent cycle scoreboard for the writeback timing fixture."""
from random import Random


def signed(x, width):
    sign = 1 << (width - 1)
    return ((x & (2 * sign - 1)) ^ sign) - sign


def alu(op, a, b):
    x, y = signed(a, 64), signed(b, 64)
    word, shift = signed(a, 32), b & 31
    results = (a+b, a-b, a & b, a | b, a ^ b, a << (b & 63), a >> (b & 63),
               x >> (b & 63), int(x < y), int(a < b), a+b, a-b, a << shift,
               (a & 0xffffffff) >> shift, word >> shift, 0xffff)
    v = results[op]
    return (signed(v, 32) if op >= 10 else v) & ((1 << 64) - 1)


def pack(*fields):
    v = 0
    for n, width in fields:
        assert 0 <= n < 1 << width
        v = (v << width) | n
    return v


def vectors(dest, stages):
    rng = Random(202609)
    rows = []
    head = tail = live = issued = done = 0
    values, metadata, extras = {}, {}, {}

    def tick(reset=False, push=False, issue=None, retire=False, status=0, old=None, new=None):
        nonlocal head, tail, live, issued, done
        old = old or {}
        pop = bool(retire and done & (1 << head))
        alloc = push and (live != 65535 or pop)
        check_data = pop and head in values
        out = ((extras[head] << 169) | (metadata[head] << 64) | values.get(head, 0)) if pop else 0
        if pop:
            live &= ~(1 << head)
            issued &= live
            done &= live
            values.pop(head, None)
            head = (head + 1) % 16
        meta, extra = rng.getrandbits(105), rng.getrandbits(128)
        if alloc:
            metadata[tail] = meta
            live |= 1 << tail
            tail = (tail + 1) % 16
        if issue is not None:
            assert live & (1 << issue) and not issued & (1 << issue)
            extras[issue] = extra
            issued |= 1 << issue
        valid = sum(1 << i for i in old)
        tags = sum(tag << (i*4) for i, (tag, _) in old.items())
        data = sum(v << (i*64) for i, (_, v) in old.items())
        inputs = pack((reset,1),(push,1),(issue is not None,1),(retire,1),(meta,105),
                      (issue or 0,4),(extra,128),(status,16),(valid,5),(tags,20),(data,320))
        tag, op, a, b = new or (0,0,0,0)
        calc = pack((new is not None,1),(tag,4),(op,4),(a,64),(b,64))
        req = dict(old)
        if new:
            req[5] = tag, alu(op,a,b)
        granted, clash, prev = 0, False, None
        for i in sorted(req)[:2]:
            slot, value = req[i]
            if prev == slot:
                clash = True
                break
            prev = slot
            assert issued & (1 << slot) and not done & (1 << slot)
            granted |= 1 << i
            done |= 1 << slot
            values[slot] = value
        done |= status
        retry = new is not None and not granted & 32
        retry_data = (tag << 64) | alu(op,a,b) if retry else 0
        state = pack((granted,6),(clash,1),(retry,1),(pop,1),(head,4),(tail,4),
                     (live.bit_count(),5),(live,16),(issued,16),(done,16))
        rows.append((calc, inputs, state, retry_data, int(check_data), out))
        return [req[i] for i in sorted(req) if not granted & (1 << i)]

    tick(reset=True)
    tick(reset=True)
    # Continuous ALU stream with a full ROB. Recycle the popped slot on the
    # same edge, then issue the newly allocated instruction one cycle later.
    for _ in range(16):
        tick(push=True)
    tick(push=True, retire=True)
    directed = [(0,0), (1,1), (2**64-1,1), (1<<63,2**64-1), (0x80000000,31),
                (0x7fffffff,32), (0x8000000000000001,63), (0xffffffff,0xffff)]
    for i in range(512):
        op = i % 16
        a, b = directed[i//16] if i < 16*len(directed) else (rng.getrandbits(64), rng.getrandbits(64))
        tick(issue=i%16, new=(i%16,op,a,b), retire=True, push=True)
    for i in range(15):
        slot = (head+1)%16
        tick(issue=slot, status=1<<slot, retire=True)
    tick(retire=True)
    assert live == 0

    # Every request mask, including holes and the 6-way burst. The denied
    # values reappear in age order on the next cycle in the EX positions.
    for mask in range(64):
        slots = [(tail+i)%16 for i in range(mask.bit_count()+1)]
        for _ in slots:
            tick(push=True)
        for s in slots:
            tick(issue=s)
        it = iter(slots)
        old = {i:(next(it),rng.getrandbits(64)) for i in range(5) if mask & (1<<i)}
        new = (next(it),mask%15,rng.getrandbits(64),rng.getrandbits(64)) if mask & 32 else None
        denied = tick(old=old, new=new, status=1<<next(it))
        while denied:
            denied = tick(old=dict(enumerate(denied,1)))
        for _ in slots:
            tick(retire=True)
    # An illegal duplicate must flag the error and keep the older payload.
    for second in [1,5]:
        tag = tail
        tick(push=True)
        old = {0:(tag,0xcafe)}
        if second == 1:
            old[1] = tag,0xbad
        tick(issue=tag,old=old,new=(tag,0,1,2) if second == 5 else None)
        tick(retire=True)
    assert live == 0 and not values
    # q inputs launch one edge before checking, ALU launches one edge earlier
    # again in the pipelined cases. Align identical requests at arbitration.
    rows = [rows[0],rows[0]] + rows
    with (dest / "vectors.hex").open("w") as f:
        for i, row in enumerate(rows):
            fields = (rows[(i+stages)%len(rows)][0],rows[(i+1)%len(rows)][1],*row[2:])
            f.write(" ".join(f"{v:x}" for v in fields)+"\n")
    return len(rows)-2
