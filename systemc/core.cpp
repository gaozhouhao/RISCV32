#include "core.hpp"
#ifdef NPC_RV64M
#include "experiments/divider/muldiv_timing.hpp"
#endif
#include <algorithm>
#include <stdexcept>

namespace rv {
namespace {
Word sext(Word v, unsigned bits) {
    const Word sign = Word(1) << (bits - 1);
    return ((v & (2 * sign - 1)) ^ sign) - sign;
}
Word load(Word v, Word addr, unsigned f3) {
    v >>= 8 * (addr & 3);
    switch (f3) {
    case 0: return sext(v, 8);
    case 1: return sext(v, 16);
    case 2: return sext(v, 32);
    case 6: return rv64 ? v : 0;
    case 4: return v & 0xff;
    case 5: return v & 0xffff;
    default: return 0;
    }
}
#ifdef NPC_RV64M
Word product(Word a, Word b, unsigned f3, bool word) {
    if (word) return sext(a * b, 32);
    if (f3 == 0) return a * b;
    // The high half of the unsigned product needs one correction for
    // each operand interpreted as negative. MULHSU signs only rs1.
    Word high = Word((__uint128_t(a) * b) >> 64);
    if (f3 != 3 && (a >> 63)) high -= b;
    if (f3 == 1 && (b >> 63)) high -= a;
    return high;
}

Word quotient_or_remainder(Word a, Word b, unsigned f3, bool word) {
    const bool sign = !(f3 & 1);
    const bool rem = f3 & 2;
    if (word) {
        a = sign ? sext(a, 32) : uint32_t(a);
        b = sign ? sext(b, 32) : uint32_t(b);
    }
    const bool neg_a = sign && (a >> 63);
    const bool neg_b = sign && (b >> 63);
    // Unsigned magnitude handles MIN / -1 without host signed overflow.
    const Word x = neg_a ? -a : a;
    const Word y = neg_b ? -b : b;
    Word value;
    if (!y) value = rem ? a : ~Word(0);
    else if (rem) value = neg_a ? -(x % y) : x % y;
    else value = neg_a != neg_b ? -(x / y) : x / y;
    return word ? sext(value, 32) : value;
}
#endif

bool serial(Word addr) { return (addr >> 12) == 0x10000; }
} // namespace

Core::Core(sc_core::sc_module_name name, Config config, const std::vector<Beat>& image)
    : sc_module(name), cfg(config), ram(image), dc(cfg.dcache_mib), bp(cfg.predictors),
      directions(cfg), loops(cfg.loop_entries), lines(cfg.lines) {
    history_mask = (uint64_t{1} << cfg.history_bits) - 1;
    ram.words.resize((size_t(cfg.ram_mib) << 20) / sizeof(Beat));
    SC_METHOD(tick);
    sensitive << clk.pos();
    dont_initialize();
}

Core::Slot Core::decode(Word pc, Beat i, Word pred) {
    Slot u;
    u.valid = true;
    u.inst = i;
    u.pc = pc;
    u.pred = pred;
    const Word imm = sext(i >> 20, 12);
    const Word upper = sext(i & 0xfffff000, 32);
    if ((pc & 3) || pc > UINT32_MAX) {
        u.op = Op::Trap;
        u.cause = (pc & 3) ? 0 : 1;
        return u;
    }
    const unsigned opcode = i & 127;
    const unsigned funct7 = i >> 25;
    if (rv64m && funct7 == 1 &&
        (opcode == 0x33 || (opcode == 0x3b && (u.f3() == 0 || u.f3() >= 4)))) {
        u.op = u.f3() < 4 ? Op::Mul : Op::Div;
        u.word_op = opcode == 0x3b;
        u.write = u.use1 = u.use2 = true;
        return u;
    }
    if (rv64 && ((opcode == 0x03 && u.f3() == 7) ||
                 (opcode == 0x23 && u.f3() >= 4) ||
                 (opcode == 0x33 && funct7 != 0 &&
                  !(funct7 == 32 && (u.f3() == 0 || u.f3() == 5))) ||
                 (opcode == 0x13 && (funct7 >> 1) != 0 &&
                  (u.f3() == 1 || (u.f3() == 5 && (funct7 >> 1) != 16))))) {
        u.op = Op::Trap;
        u.cause = 2;
        return u;
    }
    switch (opcode) {
    case 0x1b: case 0x3b: {
        const bool reg = (i & 32) != 0;
        const unsigned hi = i >> 25;
        const bool legal = (u.f3() == 0 && (!reg || hi == 0 || hi == 32)) ||
                           (u.f3() == 1 && hi == 0) ||
                           (u.f3() == 5 && (hi == 0 || hi == 32));
        if (!rv64 || !legal) {
            u.op = Op::Trap;
            u.cause = 2;
            break;
        }
        u.op = reg ? Op::Alu : Op::Imm;
        u.word_op = u.write = u.use1 = true;
        u.use2 = reg;
        u.imm = imm;
        break;
    }
    case 0x33: u.op = Op::Alu; u.write = u.use1 = u.use2 = true; break;
    case 0x13: u.op = Op::Imm; u.write = u.use1 = true; u.imm = imm; break;
    case 0x37: u.op = Op::Lui; u.write = true; u.imm = upper; break;
    case 0x17: u.op = Op::Auipc; u.write = true; u.imm = upper; break;
    case 0x03: u.op = Op::Load; u.write = u.use1 = true; u.imm = imm; break;
    case 0x23:
        u.op = Op::Store;
        u.use1 = u.use2 = true;
        u.imm = sext(((i >> 25) << 5) | u.rd(), 12);
        break;
    case 0x63:
        u.op = Op::Branch;
        u.use1 = u.use2 = true;
        u.imm = sext(((i >> 31) << 12) | ((i & 128) << 4) |
                     ((i >> 20) & 0x7e0) | ((i >> 7) & 30), 13);
        break;
    case 0x6f:
        u.op = Op::Jal;
        u.write = true;
        u.imm = sext(((i >> 31) << 20) | (i & 0xff000) |
                     ((i >> 9) & 0x800) | ((i >> 20) & 0x7fe), 21);
        break;
    case 0x67: u.op = Op::Jalr; u.use1 = !u.f3(); u.write = true; u.imm = imm; break;
    case 0x0f: if (u.f3() == 1) u.op = Op::FenceI; break;
    case 0x73:
        if (i == 0x30200073) u.op = Op::Mret;
        else if (i == 0x73 || i == 0x100073) {
            u.op = Op::Trap;
            u.cause = i == 0x73 ? 11 : 3;
        } else if (u.f3() == 1 || u.f3() == 2) {
            u.op = Op::Csr;
            u.write = u.rd() != 0;
            u.csr_write = u.f3() == 1 || u.rs1() != 0;
            u.use1 = true;
        } else if (u.f3()) {
            u.op = Op::Trap;
            u.cause = 2;
        }
        break;
    default: u.op = Op::Trap; u.cause = 2; break;
    }
    return u;
}

Core::Slot Core::execute(Slot u, Word a, Word b, bool& taken) {
    u.a = a;
    u.b = b;
    u.next = u.pc + 4;
    u.addr = a + u.imm;
    if (rv64 && u.memory()) {
        const Word bytes = Word(1) << (u.f3() & 3);
        const bool unaligned = u.addr & (bytes - 1);
        if (unaligned || u.addr > UINT32_MAX) {
            u.cause = (u.op == Op::Store ? 6 : 4) + !unaligned;
            u.op = Op::Trap;
            u.write = false;
            return u;
        }
    }
    const Word rhs = u.op == Op::Imm ? u.imm : b;
    const bool wide_shift = rv64 && !u.word_op;
    const unsigned shift = rhs & (wide_shift ? 63 : 31);
    // In RV64 immediate shifts bit 25 is shamt[5], not part of funct6.
    const unsigned hi = (u.inst >> 25) & (wide_shift && u.op == Op::Imm ? 0x7e : 0x7f);
    switch (u.op) {
    case Op::Alu: case Op::Imm:
        switch (u.f3()) {
        case 0: u.result = u.op == Op::Alu && hi == 32 ? a - b : a + rhs; break;
        case 1: u.result = a << shift; break;
        case 2: u.result = Signed(a) < Signed(rhs); break;
        case 3: u.result = a < rhs; break;
        case 4: u.result = a ^ rhs; break;
        case 5:
            if (hi == 32)
                u.result = u.word_op ? Word(int32_t(a) >> shift) : Word(Signed(a) >> shift);
            else if (!hi) u.result = u.word_op ? uint32_t(a) >> shift : a >> shift;
            else u.result = a + (u.op == Op::Imm ? shift : b);
            break;
        case 6: u.result = a | rhs; break;
        case 7: u.result = a & rhs; break;
        }
        if (u.word_op) u.result = sext(u.result, 32);
        break;
#ifdef NPC_RV64M
    case Op::Mul: u.result = product(a, b, u.f3(), u.word_op); break;
    case Op::Div: u.result = quotient_or_remainder(a, b, u.f3(), u.word_op); break;
#endif
    case Op::Lui: u.result = u.imm; break;
    case Op::Auipc: u.result = u.pc + u.imm; break;
    case Op::Jal: u.result = u.next; u.next = u.pc + u.imm; break;
    case Op::Jalr: u.result = u.next; u.next = u.addr & ~Word(1); break;
    case Op::Branch:
        switch (u.f3()) {
        case 0: taken = a == b; break;
        case 1: taken = a != b; break;
        case 4: taken = Signed(a) < Signed(b); break;
        case 5: taken = Signed(a) >= Signed(b); break;
        case 6: taken = a < b; break;
        case 7: taken = a >= b; break;
        }
        if (taken) u.next = u.pc + u.imm;
        break;
    default: break;
    }
    return u;
}

Core::Prediction Core::predict(Word pc) const {
    Direction dir;
    if (cfg.predictor != Predictor::Btb) dir.lookup = directions.lookup(pc, s.ghr);
    if (!bp.empty()) {
        const auto& e = bp[(pc >> 2) % bp.size()];
        if (e.valid && e.pc == pc) {
            dir.conditional = !e.direct_jump;
            if (cfg.loop_entries && dir.conditional && e.target < pc) {
                const bool busy = (s.d.valid && s.d.pc == pc) || (s.f.valid && s.f.pc == pc) ||
                                  (s.fetch != Idle && !s.stale && s.request == pc);
                if (!busy) dir.use_loop = loops.predict(pc, dir.loop_taken);
            }
            const bool fast = cfg.late_prediction ? dir.lookup.base : dir.final_direction();
            dir.taken = dir.conditional && (cfg.predictor == Predictor::Btb ? e.count >= 2 : fast);
            return {(e.direct_jump || dir.taken) ? e.target : pc + 4, true, dir, e.target};
        }
    }
    return {pc + 4, false, dir};
}

void Core::advance_history(State& n, bool branch, bool taken) const {
    if (s.fence == Flush) {
        n.ghr = n.resolved_ghr = 0;
        return;
    }
    auto append = [this](uint32_t history, bool bit) {
        return ((history << 1) | bit) & history_mask;
    };
    if (branch) n.resolved_ghr = append(s.resolved_ghr, taken);
    // Reconstruct from at most three live predictions, in age order. Kills
    // remove wrong-path bits. A held request contributes exactly once. A
    // branch missing the BTB only becomes visible at resolution.
    n.ghr = n.resolved_ghr;
    auto replay = [&](const Direction& d) {
        if (d.conditional) n.ghr = append(n.ghr, d.taken);
    };
    if (n.d.valid) replay(n.d.direction);
    if (n.f.valid) replay(n.f.direction);
    if (n.fetch != Idle && !n.stale) replay(n.fetch_direction);
}

void Core::train(const Slot& x, bool taken) {
    if (bp.empty()) return;
    auto& e = bp[(x.pc >> 2) % bp.size()];
    // Use the original lookup index even on a BTB miss. The IF read
    // precedes this update on a same-edge collision.
    if ((cfg.predictor == Predictor::Gshare || cfg.predictor == Predictor::Tournament)
        && x.op == Op::Branch)
        directions.train_simple(x.pc, x.direction.lookup, taken);
    // Train TAGE on its original prediction even when the loop table won.
    if (cfg.loop_entries && x.op == Op::Branch && Signed(x.imm) < 0)
        loops.train(x.pc, taken);
    // One shared entry per index. An unconditional jump never uses or
    // changes a conditional counter belonging to another instruction.
    if (x.op == Op::Jal) {
        e = {true, x.pc, x.next, 0, true};
    } else if (e.valid && e.pc == x.pc && !e.direct_jump) {
        if (cfg.predictor != Predictor::Btb) return;
        if (taken && e.count < 3) ++e.count;
        if (!taken && e.count) --e.count;
    } else if (taken) {
        e = {true, x.pc, x.next, 2, false};
    }
}

Word Core::csr_read(Word addr) const {
    switch (addr) {
    case 0xb00: return Word(counter);
    case 0xb80: return rv64 ? 0 : Word(counter >> 32);
    case 0xf11: return 0x79737978;
    case 0xf12: return 0x017f4e2e;
    case 0x300: return status;
    case 0x305: return tvec;
    case 0x341: return epc;
    case 0x342: return cause;
    default: return 0;
    }
}

void Core::commit(const CommitUnit::Action& w) {
    if (!sample.commit) return;
    ++stats.retired;
    stats.loads += w.op == Op::Load;
    stats.stores += w.op == Op::Store;
    if (sample.wen) regs.at(sample.rd) = sample.wdata;
    if (w.op == Op::Trap) {
        epc = sample.pc;
        cause = w.cause;
        status = (status & ~Word(0x88)) | 0x1800 | ((status & 8) << 4);
    } else if (w.op == Op::Mret) {
        status = (status & ~Word(8)) | 0x1880 | ((status >> 4) & 8);
    } else if (w.csr_write) {
        const Word addr = sample.inst >> 20;
        const Word value = cfg.rob_commit ? s.csr_data :
            s.w.f3() == 1 ? s.w.a : (csr_read(addr) | s.w.a);
        switch (addr) {
        case 0x300: status = value; break;
        case 0x305: tvec = value; break;
        case 0x341: epc = value; break;
        case 0x342: cause = value; break;
        case 0xb00: if (rv64) counter = value; break;
        }
    }
}

// Read acceptance is evaluated before write acceptance. A simultaneous
// AR and complete AW/W pair therefore reserve the channel in that order.
uint64_t Core::reserve_ram(State& n, Word addr, bool write, unsigned beats) {
    const auto plan = n.port.reserve(cfg, addr, write, beats, stats.cycles + 1);
    if (write) {
        ++stats.mem_writes;
        sample.mem_wr_delay = plan.delay;
        sample.mem_wr_wait = plan.wait;
        sample.mem_wr_row = plan.row;
    } else {
        ++stats.mem_reads;
        sample.mem_rd_delay = plan.delay;
        sample.mem_rd_wait = plan.wait;
        sample.mem_rd_row = plan.row;
    }
    stats.mem_wait += plan.wait;
    stats.row_hits += plan.row == MemoryPort::Hit;
    stats.row_empty += plan.row == MemoryPort::Empty;
    stats.row_conflicts += plan.row == MemoryPort::Conflict;
    return plan.delay;
}

// Registered grant, then AR handshake, then one or four R beats. A
// completion cannot grant the next reader on the same rising edge.
void Core::advance_bus(State& n, bool ready) {
    const bool refill = s.cache == RefillAddr;
    const bool if_req = cfg.cache ? refill : s.fetch == Send;
    const bool dc_req = s.lsu == DCRead;
    const bool data_req = s.lsu == LoadAddr || dc_req;
    const bool instr = s.grant == Instr;
    const Word araddr = instr ? (cfg.cache ? s.request & ~Word(15) : s.request) :
                         dc_req ? DCache::aligned(s.w.addr) : s.w.addr + (s.second_word ? 4 : 0);
    const Word timer = cfg.cache ? 0x02000000 : 0xa0000000;
    const bool clint = araddr - timer < 0x300;
    const bool ar = s.grant != None && (instr ? if_req : data_req);
    const bool r = s.owner != None && s.remaining == 1 &&
                   (s.owner == Data || cfg.cache || ready);
    const bool last = s.owner == Data ? s.lsu != DCFill || s.beat == DCache::beats - 1
                                      : !cfg.cache || s.beat == 3;
    if (s.owner == None && s.grant == None) {
        n.grant = data_req ? Data : if_req ? Instr : None;
    }
    if (ar) {
        if (!sram(araddr) && !clint) throw std::runtime_error("unsupported read address");
        sample.ar = 1;
        sample.araddr = araddr;
        if (rv64) sample.arsize = instr ? 2 : std::min(2u, s.w.f3() & 3);
        if (!instr && dc_req) {
            sample.arlen = DCache::beats - 1;
            sample.arsize = 2;
        } else if (instr && cfg.cache) {
            sample.arlen = 3;
            sample.arsize = 2;
        }
        n.owner = s.grant;
        n.grant = None;
        n.bus_addr = araddr;
        n.beat = 0;
        n.remaining = cfg.cache && !clint ? cfg.latency : 1;
        if (rv64m && !clint)
            n.remaining = reserve_ram(n, araddr, false, sample.arlen + 1);
        if (clint) {
            if (araddr != timer + 0x48 && araddr != timer + 0x4c)
                throw std::runtime_error("unsupported CLINT read");
            n.read_data = araddr == timer + 0x48 ? Beat(stats.cycles) : Beat(stats.cycles >> 32);
        } else if (!cfg.cache && !rv64m) {
            n.read_data = ram.read(araddr);
        }
        if (!instr) n.lsu = dc_req ? DCFill : LoadData;
        else if (cfg.cache) n.cache = RefillData;
    }
    if (s.remaining > 1) --n.remaining;
    if (r) {
        sample.r = 1;
        sample.rdata = (rv64m || cfg.cache) && sram(s.bus_addr) ?
            ram.read(s.bus_addr + 4 * s.beat) : s.read_data;
        if (last) {
            n.owner = None;
            n.remaining = 0;
        } else {
            ++n.beat;
            n.remaining = cfg.beat_gap;
        }
        if (s.owner == Data && s.lsu == DCFill) {
            auto& set = dc.sets[s.dc_set];
            auto& line = set.lines[s.dc_way];
            line.data[s.beat] = sample.rdata;
            if (last) {
                line.base_addr = s.bus_addr;
                line.valid = true;
                line.dirty = false;
                set.next = (s.dc_way + 1) % DCache::ways;
                if (cfg.l1d) {
                    ++stats.l2_refills;
                    sample.l2_refill = 1;
                } else {
                    ++stats.dc_refills;
                    sample.dc_refill = 1;
                }
                n.lsu = DCProbe;
                n.dc_ticks = cfg.dc_latency;
                n.dc_retry = true;
            }
        } else if (s.owner == Data) {
            const bool ld = rv64 && s.w.f3() == 3;
            n.second_word = ld && !s.second_word;
            if (ld) {
                n.w.result = s.second_word ? (uint64_t(sample.rdata) << 32) | s.w.result
                                           : sample.rdata;
            } else n.w.result = load(sample.rdata, s.w.addr, s.w.f3());
            n.w.valid = !n.second_word;
            n.lsu = n.second_word ? LoadAddr : Complete;
        } else if (cfg.cache) {
            auto& line = lines[(s.request >> 4) % lines.size()];
            line.data.at(s.beat) = sample.rdata;
            // Tap the selected refill beat. No second array port on the
            // last write, and no early restart before the full line arrives.
            const unsigned index = (s.request >> 2) & 3;
            if (rv64m && s.beat == index) n.cache_data = sample.rdata;
            if (last) {
                line.valid = true;
                line.number = s.request >> 4;
                if (!rv64m) n.cache_data = line.data[index];
                n.cache = Response;
            }
        }
    }
}

// At the data SRAM edge, transfer one naturally aligned 64-bit slice.
// A store and a following load to that slice use consecutive edges.
void Core::access_word(Slot& op, DCache::Line& line) {
    const unsigned index = (op.addr & (DCache::bytes - 1)) >> 2;
    if (op.op == Op::Load) {
        op.result = op.f3() == 3 ?
            (uint64_t(line.data[index+1]) << 32) | line.data[index] : line.data[index];
    } else {
        for (unsigned i = 0; i < (1u << op.f3()); ++i) {
            const unsigned lane = (op.addr & 3) + i;
            auto& word = line.data[index + lane / 4];
            const unsigned shift = 8 * (lane % 4);
            word = (word & ~(0xffu << shift)) | (Beat((op.b >> (8*i)) & 255) << shift);
        }
        line.dirty = true;
    }
}

void Core::align_load(Slot& op) {
    if (op.op == Op::Load && op.f3() != 3)
        op.result = load(op.result, op.addr, op.f3());
}

// Retire the older data stage into WB before moving the tag stage.
// The registered miss bit stops younger stores before their data edge.
// Hold one younger tag request during refill and reread its tags on retry
// completion, since it can alias the victim or the newly installed line.
void Core::advance_l1_pipe(State& n) {
    n.data = {};
    n.data_miss = false;
    if (s.data.valid) {
        n.w = s.data;
        if (s.data_miss) {
            ++stats.dc_misses;
            sample.dc_miss = 1;
            n.w.valid = false;
            n.l1_set = L1Data::index(s.data.addr);
            const auto& set = l1.array[n.l1_set];
            n.l1_way = set.next;
            start_l2(n, set.lines[n.l1_way].dirty);
            return;
        }
        if (s.data.memory()) {
            ++stats.dc_hits;
            sample.dc_done = sample.dc_hit = 1;
            align_load(n.w);
        }
    }
    n.tag = {};
    n.data = s.tag;
    if (!s.tag.valid || !s.tag.memory()) return;
    auto& set = l1.array[L1Data::index(s.tag.addr)];
    for (auto& line : set.lines) {
        if (line.valid && line.base_addr == DCache::aligned(s.tag.addr)) {
            // EX admits only irrevocable requests, in order. A miss in
            // the preceding data slot returned above without writing.
            if (cfg.rob_commit && n.data.op == Op::Store)
                rob.check_store(n.data.rob_id, s.data.valid ? 1u << s.data.rob_id : 0);
            access_word(n.data, line);
            return;
        }
    }
    n.data_miss = true;
}

// A single outstanding L2 lookup. A writeback carries an entire line,
// so it can allocate on an L2 miss without a read-for-ownership from RAM.
void Core::start_l2(State& n, bool writeback) {
    n.l1_wb = writeback;
    n.l1_beat = 0;
    n.dc_set = dc.index(writeback ? l1.array[n.l1_set].lines[n.l1_way].base_addr : n.w.addr);
    n.dc_ticks = cfg.dc_latency;
    n.dc_retry = false;
    n.lsu = DCProbe;
}

void Core::advance_l1_miss(State& n) {
    auto& set = l1.array[s.l1_set];
    auto& line = set.lines[s.l1_way];
    switch (s.lsu) {
    case L1Scan:
        for (unsigned way = 0; way < L1Data::ways; ++way) {
            if (!set.lines[way].dirty) continue;
            n.l1_way = way;
            start_l2(n, true);
            return;
        }
        if (s.l1_set + 1 < L1Data::sets) ++n.l1_set;
        else {
            n.dc_set = 0;
            n.lsu = DCScan;
        }
        return;
    case L1Drain:
    case L1Fill: {
        // One 64-bit transfer per cycle, no simultaneous fill and eviction.
        auto& backing = dc.sets[s.dc_set];
        auto& lower = backing.lines[s.dc_way];
        const bool wb = s.lsu == L1Drain;
        auto& dest = wb ? lower : line;
        const auto& src = wb ? line : lower;
        const unsigned i = 2*s.l1_beat;
        dest.data[i] = src.data[i];
        dest.data[i+1] = src.data[i+1];
        if (wb) sample.l1_wb_beat = s.l1_beat+1;
        else sample.l1_fill_beat = s.l1_beat+1;
        if (++n.l1_beat != DCache::beats/2) return;
        if (wb) {
            if (!lower.valid || lower.base_addr != line.base_addr)
                backing.next = (s.dc_way + 1) % DCache::ways;
            lower.base_addr = line.base_addr;
            lower.valid = lower.dirty = true;
            line.dirty = false;
            ++stats.dc_writebacks;
            sample.dc_wb = 1;
            n.l1_wb = false;
            if (s.w.op == Op::FenceI) n.lsu = L1Scan;
            else start_l2(n, false);
        } else {
            line.base_addr = lower.base_addr;
            line.valid = true;
            line.dirty = false;
            set.next = (s.l1_way+1) % L1Data::ways;
            ++stats.dc_refills;
            sample.dc_refill = 1;
            n.lsu = L1Retry;
        }
        return;
    }
    case L1Retry:
        sample.l1_retry = 1;
        n.lsu = L1Select;
        return;
    case L1Select:
        if (!line.valid || line.base_addr != DCache::aligned(s.w.addr))
            throw std::logic_error("L1 refill lost before retry");
        if (cfg.rob_commit && n.w.op == Op::Store) rob.check_store(n.w.rob_id, 0);
        access_word(n.w, line);
        n.lsu = L1Return;
        return;
    case L1Return:
        align_load(n.w);
        sample.dc_done = 1;
        n.w.valid = true;
        n.lsu = Complete;
        return;
    default: throw std::logic_error("unexpected L1 state");
    }
}

void Core::advance_dcache(State& n) {
    if (!cfg.rob_commit || !sample.commit) ++stats.dc_busy;
    if (s.lsu >= L1Scan) {
        advance_l1_miss(n);
        return;
    }
    auto& set = dc.sets.at(s.dc_set);
    const auto& op = s.w;
    auto writeback = [&](unsigned way) {
        n.dc_way = way;
        n.lsu = DCWrite;
        n.dc_ticks = cfg.dc_latency;
        n.dc_beat = 0;
        n.aw_sent = false;
    };
    if (s.lsu == DCScan) {
        for (unsigned i = 0; i < DCache::ways; ++i) {
            if (set.lines[i].dirty) {
                writeback(i);
                return;
            }
        }
        if (s.dc_set + 1 < dc.sets.size()) ++n.dc_set;
        else {
            n.w.valid = true;
            n.lsu = Complete;
        }
        return;
    }
    if (s.lsu == DCProbe) {
        if (--n.dc_ticks) return;
        const Word addr = s.l1_wb ? l1.array[s.l1_set].lines[s.l1_way].base_addr
                                  : DCache::aligned(op.addr);
        for (unsigned way = 0; way < DCache::ways; ++way) {
            auto& line = set.lines[way];
            if (!line.valid || line.base_addr != addr) continue;
            if (cfg.l1d) {
                if (!s.dc_retry) {
                    sample.l2_hit = 1;
                    sample.l2_wb_probe = s.l1_wb;
                    if (s.l1_wb) ++stats.l2_wb_hits;
                    else ++stats.l2_hits;
                }
                n.dc_way = way;
                n.lsu = s.l1_wb ? L1Drain : L1Fill;
                return;
            }
            if (!s.dc_retry) {
                ++stats.dc_hits;
                sample.dc_hit = 1;
            }
            access_word(n.w, line);
            align_load(n.w);
            sample.dc_done = 1;
            n.w.valid = true;
            n.lsu = Complete;
            return;
        }
        if (s.dc_retry) throw std::logic_error("D-cache refill lost before retry");
        if (cfg.l1d) {
            sample.l2_miss = 1;
            sample.l2_wb_probe = s.l1_wb;
            if (s.l1_wb) ++stats.l2_wb_misses;
            else ++stats.l2_misses;
        } else {
            sample.dc_miss = 1;
            ++stats.dc_misses;
        }
        // No invalidations except reset. Round-robin fills invalid ways first.
        n.dc_way = set.next;
        if (set.lines[set.next].dirty) writeback(set.next);
        else n.lsu = s.l1_wb ? L1Drain : DCRead;
        return;
    }

    // DCRead/DCFill use the same arbiter and R port as uncached loads.
    if (s.lsu == DCRead || s.lsu == DCFill) return;
    auto& victim = set.lines[s.dc_way];
    if (s.write_remaining) --n.write_remaining;
    if (s.lsu == DCWrite) {
        if (s.dc_ticks && --n.dc_ticks) return;
        if (!s.aw_sent) {
            sample.aw = 1;
            sample.awaddr = victim.base_addr;
            sample.awsize = 2;
            sample.awlen = DCache::beats - 1;
            n.aw_sent = true;
            if (cfg.split_store) return;
        }
        sample.w = 1;
        sample.data = victim.data[s.dc_beat];
        sample.mask = 15;
        if (!s.dc_beat) {
            // The controller has a single write burst buffer. Reserve the
            // channel on W0 and the B response after the final beat.
            const uint64_t tail = uint64_t(DCache::beats - 1) * cfg.beat_gap;
            n.write_remaining = reserve_ram(n, victim.base_addr, true, DCache::beats) + tail;
            sample.mem_wr_delay = n.write_remaining;
            if (cfg.l1d) {
                sample.l2_wb = 1;
                ++stats.l2_writebacks;
            } else {
                sample.dc_wb = 1;
                ++stats.dc_writebacks;
            }
        }
        if (++n.dc_beat == DCache::beats) {
            sample.wlast = 1;
            n.lsu = DCResp;
        } else n.dc_ticks = cfg.beat_gap;
    }
    if (s.lsu == DCResp) {
        sample.bready = 1;
        if (s.write_remaining != 1) return;
        sample.b = sample.bvalid = 1;
        // The victim stays locked through B, so it also holds the exact
        // payload that traversed the W channel during the preceding beats.
        for (unsigned i = 0; i < DCache::beats; ++i)
            ram.write(victim.base_addr + 4*i, victim.data[i], 15);
        victim.dirty = false;
        n.aw_sent = false;
        n.lsu = s.l1_wb ? L1Drain : op.op == Op::FenceI ? DCScan : DCRead;
    }
}

void Core::advance_store(State& n) {
    // Keep address and data stable independently until each handshake.
    const Word addr = s.w.addr + (s.second_word ? 4 : 0);
    sample.bready = s.lsu == StoreResp;
    sample.bvalid = s.bvalid || s.write_remaining == 1;
    sample.b = sample.bready && sample.bvalid;
    if (s.lsu == StoreReq && !s.aw_sent) {
        if (!sram(addr) && !serial(addr))
            throw std::runtime_error("unsupported write address");
        sample.aw = 1;
        sample.awaddr = addr;
        if (rv64) sample.awsize = std::min(2u, s.w.f3());
        n.aw_sent = true;
    }
    if (s.lsu == StoreReq && !s.w_sent && (!cfg.split_store || s.aw_sent)) {
        sample.w = sample.wlast = 1;
        n.w_sent = true;
        const unsigned lane = addr & 3;
        switch (s.w.f3()) {
        case 0:
            sample.data = (s.w.b & 255) * 0x01010101;
            sample.mask = 1u << lane;
            break;
        case 1:
            sample.data = Beat(s.w.b & 65535) << (8 * lane);
            sample.mask = (3u << lane) & 15;
            break;
        case 2: sample.data = Beat(s.w.b); sample.mask = 15; break;
        case 3:
            if (!rv64) throw std::runtime_error("SD in RV32 image");
            sample.data = Beat(uint64_t(s.w.b) >> (s.second_word ? 32 : 0));
            sample.mask = 15;
            break;
        default: throw std::runtime_error("unsupported store width");
        }
        n.store_data = sample.data;
        n.store_mask = sample.mask;
    }
    if (s.lsu == StoreReq && (rv64 ? n.aw_sent && n.w_sent : sample.aw && sample.w)) {
        n.lsu = StoreResp;
        if (rv64m && sram(addr)) n.write_remaining = reserve_ram(n, addr, true, 1);
    }
    if (s.write_remaining > 1) --n.write_remaining;
    if (!s.write_remaining && s.aw_sent && s.w_sent && !s.bvalid) {
        // Preserve the RTL reference and local UART response timing.
        if (!serial(addr)) ram.write(addr, s.store_data, s.store_mask);
        n.bvalid = true;
    }
    if (sample.b) {
        if (s.write_remaining == 1) {
            ram.write(addr, s.store_data, s.store_mask);
            n.write_remaining = 0;
        }
        if (serial(addr)) uart += char(s.store_data);
        n.bvalid = n.aw_sent = n.w_sent = false;
        n.second_word = rv64 && s.w.f3() == 3 && !s.second_word;
        n.w.valid = !n.second_word;
        n.lsu = n.second_word ? StoreReq : Complete;
    }
}

void Core::advance_fetch(State& n, bool ready) {
    const bool arready = cfg.cache ? s.cache == Lookup : s.grant == Instr && sample.ar;
    const bool if_data = cfg.cache ? s.cache == Response : sample.r && s.owner == Instr;
    if (cfg.cache && s.fetch == Send && arready) {
        const Word number = s.request >> 4;
        const auto& line = lines[number % lines.size()];
        if (line.valid && line.number == number) {
            ++stats.hits;
            n.cache_data = line.data[(s.request >> 2) & 3];
            n.cache = Response;
        } else {
            ++stats.misses;
            n.cache = RefillAddr;
        }
    }
    if (cfg.cache && if_data && ready) n.cache = Lookup;
    const bool fence = s.w.valid && s.w.op == Op::FenceI;
    n.flush_done = false;
    if (s.fence == Open && fence) n.fence = Drain;
    else if (s.fence == Drain && s.fetch == Idle && (arready || (rv64 && !cfg.cache)))
        n.fence = Flush;
    else if (s.fence == Flush) {
        for (auto& line : lines) line.valid = false;
        n.fence = Open;
        n.flush_done = true;
    }

    const bool fetch_fault = (s.fetch_pc & 3) || s.fetch_pc > UINT32_MAX;
    switch (s.fetch) {
    case Idle:
        n.stale = false;
        if (!s.f.valid && s.fence == Open && !fence && !sample.redirect &&
            !fetch_fault && !s.exception_pending) {
            n.fetch = Send;
            n.request = s.fetch_pc;
            n.predicted = sample.prediction;
        }
        break;
    case Send:
        if (sample.redirect) n.stale = true;
        if (arready) n.fetch = Waiting;
        break;
    case Waiting:
        if (if_data && ready) {
            n.fetch = Idle;
            n.stale = false;
        } else if (sample.redirect) n.stale = true;
        break;
    }
    if (sample.redirect || fence) {
        n.f.valid = false;
        n.exception_pending = false;
        if (sample.redirect) n.fetch_pc = sample.target;
        else if (s.f.valid) n.fetch_pc = s.f.pc;
    } else if (s.f.valid) {
        if (sample.f_ready) n.f.valid = false;
    } else if (fetch_fault && !s.exception_pending) {
        n.f = decode(s.fetch_pc, 0, 0);
        n.exception_pending = true;
    } else if (if_data && ready && !s.stale && s.fence == Open) {
        n.f = decode(s.request, cfg.cache ? s.cache_data : sample.rdata, s.predicted);
        n.fetch_pc = s.predicted;
    }
    if (if_data && ready && (sample.redirect || fence || s.stale || s.fence != Open))
        ++stats.dropped;
}

// RV64IM: a registered response between the synchronous I-cache and IF/ID.
// An accepted request owns that slot until it is consumed or discarded.
// At most one outstanding miss (or one uncached request) can own the port.
void Core::advance_im_fetch(State& n, const Prediction& prediction, bool fence) {
    const bool response = s.cache == Response;
    const bool outstanding = s.fetch != Idle && !response;
    const bool kill = sample.redirect || fence;
    // In two-stage mode the bank reads are sampled with the base read.
    // Only the base drives this cycle's speculative PC. The registered
    // override can gate the next request, but cannot send a new PC until
    // the following cycle. Older redirects and FENCE.I always win.
    n.override_pending = false;
    if (s.override_pending && !kill) {
        sample.bp_override = 1;
        sample.override_pc = s.override_pc;
        n.fetch_pc = n.predicted = s.override_pc;
        n.fetch_direction.taken = s.fetch_direction.final_direction();
    }
    sample.if_response = response;
    if (response) {
        sample.if_pc = s.request;
        sample.if_data = s.cache_data;
    }

    // The shared bus still uses a registered grant. Even a killed read
    // must drain, and a blocked decoder cannot tie up the R channel.
    if (!cfg.cache && sample.ar && s.grant == Instr) n.fetch = Waiting;
    if (!cfg.cache && sample.r && s.owner == Instr) {
        n.cache_data = sample.rdata;
        n.cache = Response;
    }
    if (kill) {
        n.f.valid = n.exception_pending = false;
        n.fetch_pc = fence ? sample.npc : sample.target;
        n.stale = outstanding;
        if (fence) n.fence = Drain;
    } else if (sample.f_ready) {
        n.f.valid = false;
    }
    if (outstanding) return; // includes the last refill/write edge

    if (response) {
        if (kill || s.stale) {
            sample.if_drop = 1;
            ++stats.dropped;
        } else {
            if (n.f.valid) return; // hold data, PC and prediction under backpressure
            n.f = decode(s.request, s.cache_data, n.predicted);
            n.f.btb_hit = s.predicted_hit;
            n.f.direction = n.fetch_direction;
            if (s.exception_pending) {
                n.f.op = Op::Trap;
                n.f.cause = (s.request & 3) ? 0 : 1;
            }
        }
        sample.if_take = 1;
        n.cache = Lookup;
        n.fetch = Idle;
        n.stale = false;
    }
    if (kill) return;
    if (s.fence == Drain) {
        n.fence = Flush;
        return;
    }
    if (s.fence == Flush) {
        for (auto& line : lines) line.valid = false;
        for (auto& e : bp) e.valid = false;
        n.fence = Open;
        n.fence_pending = false;
        return;
    }
    if (s.exception_pending || n.trap_pending || n.fence_pending) return;
    // npc/vsrc/ICACHE.sv asserts ARREADY only in IDLE. Consuming
    // the registered RESP does not open the request port until next edge.
    if (cfg.ysyx_icache && response) return;
    if (sample.bp_override) {
        sample.bp_bubble = 1; // would otherwise have accepted a fetch
        return;
    }

    // Legacy single-port reservation or a real bank conflict without
    // buffer space. An override or prior backpressure takes precedence.
    if (sample.bp_port_busy) {
        sample.bp_port_stall = 1;
        return;
    }

    // PC advances only on acceptance. A hit registers exactly one word;
    // the old response may advance to IF/ID on this same clock edge.
    sample.if_accept = 1;
    // Preserve the lookup at acceptance, even if a later update aliases it
    // while the request waits for a refill or a free decoder slot.
    n.predicted_hit = prediction.hit;
    n.fetch_direction = prediction.direction;
    if (cfg.late_prediction && prediction.direction.conditional &&
        prediction.direction.taken != prediction.direction.final_direction()) {
        n.override_pending = true;
        n.override_pc = prediction.direction.final_direction() ? prediction.target : s.fetch_pc + 4;
    }
    n.request = s.fetch_pc;
    n.predicted = sample.prediction;
    n.fetch_pc = sample.prediction;
    n.fetch = Waiting;
    if ((s.fetch_pc & 3) || !sram(s.fetch_pc)) {
        // Carry speculative faults like data, so a redirect can squash them.
        n.exception_pending = true;
        n.cache = Response;
        n.cache_data = 0;
    } else if (!cfg.cache) {
        n.fetch = Send;
    } else {
        const Word number = s.fetch_pc >> 4;
        const auto& line = lines[number % lines.size()];
        if (line.valid && line.number == number) {
            sample.if_hit = 1;
            ++stats.hits;
            n.cache_data = line.data[(s.fetch_pc >> 2) & 3];
            n.cache = Response;
        } else {
            sample.if_miss = 1;
            ++stats.misses;
            n.cache = RefillAddr;
        }
    }
}

// The newly issued ALU result is the youngest writeback candidate.
// Its EX slot has already been reserved, even if all ports are busy.
void Core::finish_rob(State& n, const Slot& u, const CommitUnit::Action& action) {
    if (u.valid) {
        rob.issue(u.rob_id, u.pc, u.inst, u.op, u.next, u.cause,
                  u.memory() && !sram(u.addr), u.csr_write);
        if (!u.memory() && u.op != Op::Mul && u.op != Op::Div &&
            u.op != Op::FenceI && u.op != Op::Csr)
            rob.complete(u.rob_id, u.op, u.pc, u.result);
    }
    if (n.w.valid && n.w.op == Op::FenceI)
        rob.complete(n.w.rob_id, n.w.op, n.w.pc, 0);

    if (sample.commit) {
        rob.retire(action.id, action.op, action.cause, tvec, epc, sample);
        if (action.redirect()) rob.squash_younger();
        if (cfg.rob_commit && sample.wen) writers.retire(sample.rd, action.id);
    }
    // A younger write on this same edge wins over the retirement clear.
    if (cfg.rob_commit && u.valid && u.write) writers.issue(u.rd(), u.rob_id, u.op);
    if (sample.f_valid && sample.f_ready) {
        auto& d = n.d;
        d.rob_id = rob.allocate(d.pc, d.inst, d.op, d.write ? d.rd() : 0);
    }
    // An outstanding memory operation owns W even when W.valid is low.
    unsigned live = n.d.valid + n.tag.valid + n.data.valid + (n.w.valid || n.lsu != Free);
    for (const auto& x : n.x) live += x.valid;
    if (cfg.rob_commit) {
        auto tag = [](const Slot& slot) { return slot.valid ? 1u << slot.rob_id : 0u; };
        unsigned owners = tag(n.d) | tag(n.tag) | tag(n.data) | tag(n.w);
        if (n.lsu != Free) owners |= 1u << n.w.rob_id;
        for (const auto& x : n.x) owners |= tag(x);
        rob.end_active(stats.rob, owners, live);
    } else rob.end(stats.rob, live);
}

void Core::tick() {
    if (reset.read()) {
        s = State{};
        dc.reset();
        directions.reset();
        loops.reset();
        if (cfg.l1d) l1.reset();
        for (auto& e : bp) e.valid = false;
        for (auto& line : lines) line.valid = false;
        status = 0x1800;
        tvec = epc = cause = 0;
        stats = {};
        if (cfg.uses_rob()) rob.reset();
        writers = {};
        uart.clear();
        if (rv64) counter = 0;
        else ++counter; // The RV32 RTL counts even on reset edges.
        return;
    }
    State n = s;
    auto& p = sample;
    p = {};
    p.fetch_pc = s.fetch_pc;
    const auto prediction = predict(s.fetch_pc);
    p.prediction = prediction.next;
    p.ghr = s.ghr;
    p.resolved_ghr = s.resolved_ghr;
    p.pht_index = prediction.direction.lookup.index;
    p.if_state = s.fetch;
    p.stale = s.stale;
    p.fence_state = s.fence;
    p.fence_pending = s.fence_pending;
    p.grant = s.grant;
    p.owner = s.owner;
    p.cache_state = s.cache;
    p.lsu_state = s.lsu;
    const uint64_t now = stats.cycles + 1; // unaffected by CSR writes to mcycle
    if (cfg.uses_rob()) rob.begin(now, cfg.write_ports());
    const auto& w = s.w;
    CommitUnit::Action action;
    if (cfg.rob_commit) {
        action = CommitUnit::select(rob, tvec, epc, p);
        stats.rob.head_commit = true;
    } else if (w.valid) {
        action = {w.rob_id, w.op, w.cause, w.csr_write};
        p.commit = 1;
        p.pc = w.pc;
        p.inst = w.inst;
        p.npc = w.op == Op::Trap ? tvec & ~Word(3) : w.op == Op::Mret ? epc : w.next;
        p.ebreak = w.op == Op::Trap && w.cause == 3;
        p.mmio = w.memory() && !sram(w.addr);
        p.wen = w.write && w.rd() && w.op != Op::Trap;
        const Word value = w.op == Op::Csr ? csr_read(w.inst >> 20) : w.result;
        if (cfg.uses_rob() && w.op == Op::Csr && !rob.complete(w.rob_id, w.op, w.pc, value))
            throw std::logic_error("retiring CSR denied first ROB port");
        if (p.wen) {
            p.rd = w.rd();
            p.wdata = cfg.write_ports() ? rob.read_result(w.rob_id, value) : value;
            if (p.wdata != value) throw std::logic_error("ROB and W data disagree");
        }
    }
    const bool trap = action.redirect();
    // In active mode W is just the registered response/bypass. Its lifetime
    // is independent of which instruction the ROB retires.
    if (w.valid) {
        n.w.valid = false;
        n.lsu = Free;
    }

    if constexpr (rv64m) {
        p.lsu_busy = s.lsu != Free && s.lsu != Complete;
        if (cfg.l1d) {
            // A hit can overlap retirement. Count only unhidden WB bubbles
            // in dc_busy, and the full union of active cycles in l1_active.
            const bool probing = (s.tag.valid && s.tag.memory()) ||
                                 (s.data.valid && s.data.memory());
            p.l1_active = probing || s.lsu >= DCProbe;
            stats.l1_active += p.l1_active;
            if (probing && !p.commit && s.lsu == Free) {
                p.dc_lookup = p.lsu_busy = true;
                ++stats.dc_busy;
            }
        } else p.dc_lookup = s.lsu == DCProbe && !s.dc_retry;
        p.ic_refill = s.cache == RefillAddr || s.cache == RefillData;
    }
    p.second_word = s.second_word;
    // The registered LSU response has priority over EX port requests.
    // CSR reads run only at the head, once older memory operations drain.
    if constexpr (rv64m) {
        if (cfg.l1d && (s.lsu == Free || s.lsu == Complete)) advance_l1_pipe(n);
        advance_bus(n, s.fetch == Waiting && s.cache != Response);
        if (s.lsu >= DCProbe) advance_dcache(n);
        else advance_store(n);
        if (cfg.uses_rob() && n.w.valid && n.w.memory() &&
            !rob.complete(n.w.rob_id, n.w.op, n.w.pc, n.w.result))
            throw std::logic_error("unbuffered LSU response denied ROB port");
    }

    // The four ordered EX reservations double as finite holding slots.
    // A ready result keeps requesting until accepted. No extra FIFO.
    unsigned count = 0;
    bool div_busy = false, csr_pending = false, control_pending = false;
    for (const Slot& x : s.x) {
        if (!x.valid) break;
        ++count;
        csr_pending |= x.csr_write;
        control_pending |= x.control();
        div_busy |= x.op == Op::Div && x.ready_at > now;
        if (cfg.rob_commit && x.op == Op::Csr && x.rob_id == rob.head() &&
            !rob.ready(x.rob_id)) {
            // A single serialized read/modify register. Neither CSR state
            // nor the integer register file changes until the next edge.
            const Word old = csr_read(x.inst >> 20);
            n.csr_data = x.f3() == 1 ? x.a : old | x.a;
            if (!rob.complete(x.rob_id, x.op, x.pc, old))
                throw std::logic_error("head CSR denied write port");
        }
        if (cfg.uses_rob() && x.ready_at <= now && !rob.ready(x.rob_id) &&
            !x.memory() && x.op != Op::Csr && x.op != Op::FenceI)
            rob.complete(x.rob_id, x.op, x.pc, x.result);
        if (x.ready_at == now) {
            if (x.op == Op::Mul) p.mul_done_pc = x.pc;
            if (x.op == Op::Div) p.div_done_pc = x.pc;
        }
    }
    // EX bypass reads the reserved result directly. It can feed the next
    // instruction even while waiting for a ROB write port. Newest wins.
    bool detached_wait = false;
    auto operand = [&](unsigned reg, bool used) -> Word {
        if (!used || !reg || !s.d.valid) return 0;
        for (unsigned i = count; i > 0; --i) {
            const auto& x = s.x[i-1];
            if (!x.write || x.rd() != reg) continue;
            if (x.ready_at <= now && x.op != Op::Load && x.op != Op::Csr) return x.result;
            p.raw_stall = 1;
            p.raw_load |= x.op == Op::Load;
            p.raw_md |= x.op == Op::Mul || x.op == Op::Div;
            return 0;
        }
        if (cfg.rob_commit) {
            const auto& writer = writers[reg];
            if (!writer.valid) return regs.at(reg);
            if (p.wen && action.id == writer.id) return p.wdata;
            if (w.valid && w.op == Op::Load && w.rob_id == writer.id) return w.result;
            for (const auto& x : s.bypass)
                if (x.valid && x.id == writer.id) return x.data;
            detached_wait |= writer.op != Op::Load && writer.op != Op::Csr;
            // No extra ROB source ports. A result that has left EX waits
            // for the single architectural write port if no bypass remains.
            p.raw_stall = 1;
            p.raw_load |= writer.op == Op::Load;
            p.raw_md |= writer.op == Op::Mul || writer.op == Op::Div;
            return 0;
        }
        if (cfg.l1d) {
            // An unregistered SRAM result cannot bypass into EX. A newer
            // integer result riding behind a load may already be forwarded.
            for (const Slot* stage : {&s.tag, &s.data}) {
                if (!stage->valid || !stage->write || stage->rd() != reg) continue;
                if (stage->op != Op::Load) return stage->result;
                p.raw_stall = p.raw_load = true;
                return 0;
            }
        }
        if (s.lsu != Free && !w.valid && w.write && w.rd() == reg) {
            p.raw_stall = 1;
            p.raw_load |= w.op == Op::Load;
            return 0;
        }
        return p.wen && p.rd == reg ? p.wdata : regs.at(reg);
    };
    const Word a = operand(s.d.rs1(), s.d.use1);
    const Word b = operand(s.d.rs2(), s.d.use2);
    const Slot& head = s.x.front();
    // W retains a pending transaction through the final response edge.
    // Only the legacy path routes non-memory results through it.
    p.x_ready = rv64m ? !trap && (s.lsu == Free || s.lsu == Complete)
                      : s.lsu == Free && !w.valid;
    const bool cached = head.valid && head.memory() && sram(head.addr);
    const bool in_pipe = s.tag.valid || s.data.valid;
    const bool serializing = head.control() || head.op == Op::FenceI || head.op == Op::Csr ||
                             (head.memory() && !cached);
    if (cfg.l1d && (s.data_miss || (in_pipe && (serializing || cfg.l1_blocking))))
        p.x_ready = 0;
    const bool direct = cfg.rob_commit && !head.memory() && head.op != Op::FenceI;
    if (cfg.rob_commit && head.valid) {
        if (direct) {
            // Ordinary results never enter the ordered LSU. An exception
            // remains in EX as an issue barrier until its precise redirect.
            p.x_ready = !trap && !head.control() &&
                        (head.op != Op::Csr || rob.ready(head.rob_id));
        } else if (!cached || (head.op == Op::Store && !cfg.l1d)) {
            // MMIO, non-pipelined stores and FENCE.I must own the head
            // after this edge. The in-order L1 pipe has its own guard:
            // faults resolve in EX, controls block younger issue and an
            // older miss freezes the next tag before it can mutate data.
            const unsigned next = (rob.head() + p.commit) % Rob::capacity;
            if (next != head.rob_id || trap) {
                stats.rob.ordered_stalls += !!p.x_ready;
                p.x_ready = 0;
            }
        }
    }
    if (cfg.write_ports() && p.x_ready && head.valid && rob.blocks_exit(head.rob_id))
        p.x_ready = 0;
    p.x_valid = head.valid && head.ready_at <= now;
    if (p.x_valid) p.x_pc = head.pc;
    const bool dequeue = p.x_valid && p.x_ready;
    const bool full = count == s.x.size() && !dequeue;
    stats.rob.detached_raw += detached_wait;
    p.ex_count = count;
    p.full_stall = s.d.valid && full;
    p.div_stall = s.d.valid && s.d.op == Op::Div && div_busy;
    p.d_ready = !full && !p.raw_stall && !p.div_stall &&
                !(rv64m && (trap || control_pending));
    p.d_valid = s.d.valid;
    if (p.d_valid) p.d_pc = s.d.pc;
    const bool issue = p.d_ready && p.d_valid;
    bool taken = false;
    Slot result = issue ? execute(s.d, a, b, taken) : Slot{};
#ifdef NPC_RV64M
    if (issue && (result.op == Op::Mul || result.op == Op::Div)) {
        p.mul_issue = result.op == Op::Mul;
        p.div_issue = result.op == Op::Div;
        const auto timing = p.mul_issue ? muldiv::multiply :
            muldiv::divide(a, b, result.word_op, !(result.f3() & 1));
        p.m_latency = timing.latency;
        result.ready_at = now + timing.latency;
    }
#endif
    const bool branch = issue && s.d.op == Op::Branch && (s.d.f3() & 6) != 2;
    const bool miss = branch && result.next != s.d.pred;
    const bool jal = issue && s.d.op == Op::Jal;
    const bool jalr = issue && s.d.op == Op::Jalr;
    // Compare the actual next PC with the prediction captured at fetch.
    // With prediction disabled retain the old unconditional flush.
    const bool predict_jal = rv64m && cfg.jal_btb && !bp.empty();
    const bool jal_redirect = jal && (!predict_jal || result.next != s.d.pred);
    p.redirect = trap || miss || jal_redirect || jalr;
    if (p.redirect) p.target = trap ? p.npc : result.next;
    p.f_valid = s.f.valid && !p.redirect;
    if (p.f_valid) p.f_pc = s.f.pc;
    const bool hazard = p.f_valid && (s.f.inst == 0x73 || s.f.op == Op::Mret) &&
        ((s.d.valid && s.d.csr_write) || csr_pending || action.csr_write);
    p.f_ready = !p.redirect && !s.trap_pending && (!s.d.valid || p.d_ready) &&
                !hazard && !s.fence_pending;

    if (cfg.rob_commit && rob.size() == Rob::capacity && !p.commit) {
        stats.rob.full_stalls += p.f_valid && p.f_ready;
        p.f_ready = 0;
    }

    if (dequeue && !direct) {
        if (cfg.rob_commit) rob.dispatch_lsu(head.rob_id);
        // Non-memory results follow older references through both registers
        // to avoid overtaking or a second WB port. Bypass when empty.
        const bool staged = cfg.l1d && (cached || in_pipe);
        if (staged) n.tag = head;
        else {
            n.w = head;
            n.w.valid = !head.memory();
        }
        if (cfg.dcache_mib && cached) {
            p.dc_access = 1;
            p.dc_addr = head.addr;
            if (!cfg.l1d) {
                n.lsu = DCProbe;
                n.dc_ticks = cfg.dc_latency;
                n.dc_retry = false;
                n.dc_set = dc.index(head.addr);
            }
        } else if (cfg.dcache_mib && head.op == Op::FenceI) {
            // Clean one set at a time before retiring FENCE.I. The frontend
            // then drains any older fetch and invalidates its own array.
            n.w.valid = false;
            n.lsu = cfg.l1d ? L1Scan : DCScan;
            n.l1_set = n.dc_set = 0;
        } else if (head.op == Op::Load) n.lsu = LoadAddr;
        else if (head.op == Op::Store) n.lsu = StoreReq;
    }
    if (cfg.rob_commit) {
        // No extra ROB read ports. Eviction is safe: the scoreboard then
        // blocks the consumer until retirement. Invalidate before tag reuse.
        if (p.commit)
            for (auto& x : n.bypass)
                if (x.id == action.id) x.valid = false;
        if (dequeue && direct && head.write && head.rd() && head.op != Op::Csr &&
            !(p.commit && head.rob_id == action.id)) {
            n.bypass[1] = n.bypass[0];
            n.bypass[0] = {true, head.rob_id, head.result};
        }
    }
    if (dequeue) {
        if (direct) ++stats.rob.direct;
        for (unsigned i = 1; i < count; ++i) n.x[i-1] = s.x[i];
        n.x[--count].valid = false;
    }
    if (trap) n.x = {};
    else if (issue) n.x[count] = result;
    if (issue) n.d.valid = false;
    if (p.redirect) {
        n.d.valid = n.fence_pending = n.trap_pending = false;
    } else {
        if (s.flush_done) n.fence_pending = false;
        if (p.f_valid && p.f_ready) {
            n.d = s.f;
            if (s.f.control()) n.trap_pending = true;
            if (s.f.op == Op::FenceI) n.fence_pending = true;
        }
    }
    if constexpr (rv64m) {
        if (cfg.predictor == Predictor::Tage) {
            const auto& query = prediction.direction.lookup.training;
            const auto writes = branch ? directions.train_tage(result.pc, result.direction.lookup, taken)
                                       : TagePorts::Writes{};
            const auto plan = directions.ports.plan(query, writes);
            p.bp_port_busy = plan.blocked || (cfg.shared_direction_port && branch);
            advance_im_fetch(n, prediction, action.op == Op::FenceI);
            directions.ports.clock(query, writes, plan, p, stats);
            if (writes.mask) {
                if (n.d.valid) writes.bypass(n.d.direction.lookup.training);
                if (n.f.valid) writes.bypass(n.f.direction.lookup.training);
                if (n.fetch != Idle && !n.stale) writes.bypass(n.fetch_direction.lookup.training);
            }
        } else advance_im_fetch(n, prediction, action.op == Op::FenceI);
        if (cfg.predictor != Predictor::Btb) advance_history(n, branch, taken);
    } else {
        const bool response_ready = s.fetch == Waiting && (!s.f.valid || p.f_ready);
        advance_bus(n, response_ready);
        advance_store(n);
        advance_fetch(n, response_ready);
    }
    if (branch || (jal && predict_jal)) train(result, taken);
    if (cfg.uses_rob()) finish_rob(n, result, action);
    commit(action);
    if (!(rv64 && action.csr_write && (p.inst >> 20) == 0xb00)) ++counter;
    s = n;
    ++stats.cycles;
    stats.branches += branch;
    stats.taken += branch && taken;
    stats.mispred += miss;
    if constexpr (rv64m) {
        p.br_resolve = branch;
        p.br_btb_hit = branch && result.btb_hit;
        p.br_mispred = miss;
        p.br_index = branch ? result.direction.lookup.index : 0;
        p.br_provider = branch ? result.direction.lookup.provider : 0;
        p.br_taken = branch && taken;
        p.br_pred_taken = branch && result.direction.taken;
        p.br_loop_used = branch && result.direction.use_loop;
        p.br_tage_taken = branch && cfg.predictor == Predictor::Tage && result.direction.lookup.prediction;
        stats.loop_uses += p.br_loop_used;
        stats.loop_exits += p.br_loop_used && !taken;
        if (p.br_loop_used && p.br_tage_taken != p.br_pred_taken) {
            if (p.br_pred_taken == p.br_taken) ++stats.loop_help;
            else ++stats.loop_hurt;
        }
        stats.bp_port_stalls += p.bp_port_stall;
        stats.bp_overrides += p.bp_override;
        stats.bp_bubbles += p.bp_bubble;
        stats.direction_misses += p.br_taken != p.br_pred_taken;
        stats.btb_hits += p.br_btb_hit;
        stats.btb_hit_mispred += miss && result.btb_hit;
        p.jal_resolve = jal;
        p.jal_btb_hit = jal && result.btb_hit;
        p.jalr_resolve = jalr;
        stats.jal += jal;
        stats.jal_btb_hits += p.jal_btb_hit;
        stats.jal_redirects += jal_redirect;
        // Count canonical returns only. No speculative return stack yet.
        stats.returns += jalr && !result.rd() &&
                         (result.rs1() == 1 || result.rs1() == 5) && !result.imm;
    }
    stats.jumps += jal || jalr;
    stats.multiplies += p.mul_issue;
    stats.divides += p.div_issue;
    stats.full_stalls += p.full_stall;
    stats.div_stalls += p.div_stall;
    stats.raw += p.raw_stall;
    stats.decode_wait += p.d_valid && !p.d_ready;
    stats.redirects += p.redirect;
    p.regs = regs;
    p.mstatus = status;
    p.mtvec = tvec;
    p.mepc = epc;
    p.mcause = cause;
    p.mcycle = Word(counter);
    p.mcycleh = Word(counter >> 32);
}
} // namespace rv
