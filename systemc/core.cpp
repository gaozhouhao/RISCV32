#include "core.hpp"
#include <algorithm>
#include <stdexcept>

namespace rv {
namespace {
Word sext(Word v, unsigned bits) {
    const Word sign = 1u << (bits - 1);
    return ((v & (2 * sign - 1)) ^ sign) - sign;
}
Word load(Word v, Word addr, unsigned f3) {
    v >>= 8 * (addr & 3);
    switch (f3) {
    case 0: return sext(v, 8);
    case 1: return sext(v, 16);
    case 2: return v;
    case 4: return v & 0xff;
    case 5: return v & 0xffff;
    default: return 0;
    }
}
bool serial(Word addr) { return (addr >> 12) == 0x10000; }
bool sram(Word addr) { return addr - base < ram_bytes; }
} // namespace

Core::Core(sc_core::sc_module_name name, Config config, const std::vector<Word>& image)
    : sc_module(name), cfg(config), ram(image), bp(cfg.predictors), lines(cfg.lines) {
    SC_METHOD(tick);
    sensitive << clk.pos();
    dont_initialize();
}

Core::Slot Core::decode(Word pc, Word i, Word pred) {
    Slot u;
    u.valid = true;
    u.inst = i;
    u.pc = pc;
    u.pred = pred;
    const Word imm = sext(i >> 20, 12);
    const Word upper = i & 0xfffff000;
    if (pc & 3) {
        u.op = Op::Trap; // IFU instruction address misaligned
        return u;
    }
    switch (i & 127) {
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
    const Word rhs = u.op == Op::Imm ? u.imm : b;
    const unsigned shift = rhs & 31;
    const unsigned hi = u.inst >> 25;
    switch (u.op) {
    case Op::Alu: case Op::Imm:
        switch (u.f3()) {
        case 0: u.result = u.op == Op::Alu && hi == 32 ? a - b : a + rhs; break;
        case 1: u.result = a << shift; break;
        case 2: u.result = int32_t(a) < int32_t(rhs); break;
        case 3: u.result = a < rhs; break;
        case 4: u.result = a ^ rhs; break;
        case 5:
            if (hi == 32) u.result = Word(int32_t(a) >> shift);
            else if (!hi) u.result = a >> shift;
            else u.result = a + (u.op == Op::Imm ? shift : b);
            break;
        case 6: u.result = a | rhs; break;
        case 7: u.result = a & rhs; break;
        }
        break;
    case Op::Lui: u.result = u.imm; break;
    case Op::Auipc: u.result = u.pc + u.imm; break;
    case Op::Jal: u.result = u.next; u.next = u.pc + u.imm; break;
    case Op::Jalr: u.result = u.next; u.next = u.addr & ~1u; break;
    case Op::Branch:
        switch (u.f3()) {
        case 0: taken = a == b; break;
        case 1: taken = a != b; break;
        case 4: taken = int32_t(a) < int32_t(b); break;
        case 5: taken = int32_t(a) >= int32_t(b); break;
        case 6: taken = a < b; break;
        case 7: taken = a >= b; break;
        }
        if (taken) u.next = u.pc + u.imm;
        break;
    default: break;
    }
    return u;
}

Word Core::predict(Word pc) const {
    if (!bp.empty()) {
        const auto& e = bp[(pc >> 2) % bp.size()];
        if (e.valid && e.pc == pc && e.count >= 2) return e.target;
    }
    return pc + 4;
}

void Core::train(const Slot& x, bool taken) {
    if (bp.empty()) return;
    auto& e = bp[(x.pc >> 2) % bp.size()];
    if (e.valid && e.pc == x.pc) {
        if (taken && e.count < 3) ++e.count;
        if (!taken && e.count) --e.count;
    } else if (taken) {
        e = {true, x.pc, x.next, 2};
    }
}

Word Core::csr_read(Word addr) const {
    switch (addr) {
    case 0xb00: return Word(counter);
    case 0xb80: return Word(counter >> 32);
    case 0xf11: return 0x79737978;
    case 0xf12: return 0x017f4e2e;
    case 0x300: return status;
    case 0x305: return tvec;
    case 0x341: return epc;
    case 0x342: return cause;
    default: return 0;
    }
}

void Core::commit() {
    const Slot& w = s.w;
    if (!w.valid) return;
    ++stats.retired;
    stats.loads += w.op == Op::Load;
    stats.stores += w.op == Op::Store;
    if (sample.wen) regs.at(sample.rd) = sample.wdata;
    if (w.op == Op::Trap) {
        epc = w.pc;
        cause = w.cause;
        status = (status & ~0x88u) | 0x1800 | ((status & 8) << 4);
    } else if (w.op == Op::Mret) {
        status = (status & ~8u) | 0x1880 | ((status >> 4) & 8);
    } else if (w.csr_write) {
        const Word addr = w.inst >> 20;
        const Word value = w.f3() == 1 ? w.a : (csr_read(addr) | w.a);
        switch (addr) {
        case 0x300: status = value; break;
        case 0x305: tvec = value; break;
        case 0x341: epc = value; break;
        case 0x342: cause = value; break;
        // CSR.sv increments mcycle unconditionally, overriding writes.
        }
    }
}

// Registered grant, then AR handshake, then one or four R beats. A
// completion cannot grant the next reader on the same rising edge.
void Core::advance_bus(State& n, bool ready) {
    const bool refill = s.cache == RefillAddr;
    const bool if_req = cfg.cache ? refill : s.fetch == Send;
    const bool data_req = s.lsu == LoadAddr;
    const bool instr = s.grant == Instr;
    const Word araddr = instr ? (cfg.cache ? s.request & ~15u : s.request) : s.w.addr;
    const Word timer = cfg.cache ? 0x02000000 : 0xa0000000;
    const bool clint = araddr - timer < 0x300;
    const bool ar = s.grant != None && (instr ? if_req : data_req);
    const bool r = s.owner != None && s.remaining == 1 &&
                   (s.owner == Data || cfg.cache || ready);
    const bool last = !cfg.cache || s.owner == Data || s.beat == 3;
    if (s.owner == None && s.grant == None) {
        n.grant = data_req ? Data : if_req ? Instr : None;
    }
    if (ar) {
        if (!sram(araddr) && !clint) throw std::runtime_error("unsupported read address");
        sample.ar = 1;
        sample.araddr = araddr;
        // LSU leaves ARSIZE undriven, top ties AWSIZE to zero.
        if (instr && cfg.cache) {
            sample.arlen = 3;
            sample.arsize = 2;
        }
        n.owner = s.grant;
        n.grant = None;
        n.bus_addr = araddr;
        n.beat = 0;
        n.remaining = cfg.cache && !clint ? cfg.latency : 1;
        if (clint) {
            if (araddr != timer + 0x48 && araddr != timer + 0x4c)
                throw std::runtime_error("unsupported CLINT read");
            n.read_data = araddr == timer + 0x48 ? Word(stats.cycles) : Word(stats.cycles >> 32);
        } else if (!cfg.cache) {
            n.read_data = ram.read(araddr);
        }
        if (!instr) n.lsu = LoadData;
        else if (cfg.cache) n.cache = RefillData;
    }
    if (s.remaining > 1) --n.remaining;
    if (r) {
        sample.r = 1;
        sample.rdata = cfg.cache && sram(s.bus_addr) ?
            ram.read(s.bus_addr + 4 * s.beat) : s.read_data;
        if (last) {
            n.owner = None;
            n.remaining = 0;
        } else ++n.beat;
        if (s.owner == Data) {
            n.w.result = load(sample.rdata, s.w.addr, s.w.f3());
            n.w.valid = true;
            n.lsu = Complete;
        } else if (cfg.cache) {
            auto& line = lines[(s.request >> 4) % lines.size()];
            line.data.at(s.beat) = sample.rdata;
            if (last) {
                line.valid = true;
                line.number = s.request >> 4;
                n.cache_data = line.data[(s.request >> 2) & 3];
                n.cache = Response;
            }
        }
    }
}

void Core::advance_store(State& n) {
    // AW and W have independent valid registers. LSU.sv changes state
    // only on simultaneous transfers, even if both have already completed.
    sample.bready = s.lsu == StoreResp;
    sample.bvalid = s.bvalid;
    sample.b = sample.bready && sample.bvalid;
    if (s.lsu == StoreReq && !s.aw_sent) {
        if (!sram(s.w.addr) && !serial(s.w.addr))
            throw std::runtime_error("unsupported write address");
        sample.aw = 1;
        sample.awaddr = s.w.addr;
        n.aw_sent = true;
    }
    if (s.lsu == StoreReq && !s.w_sent && (!cfg.split_store || s.aw_sent)) {
        sample.w = 1;
        n.w_sent = true;
        const unsigned lane = s.w.addr & 3;
        switch (s.w.f3()) {
        case 0:
            sample.data = (s.w.b & 255) * 0x01010101;
            sample.mask = 1u << lane;
            break;
        case 1:
            sample.data = (s.w.b & 65535) << (8 * lane);
            sample.mask = (3u << lane) & 15;
            break;
        case 2: sample.data = s.w.b; sample.mask = 15; break;
        default: throw std::runtime_error("unsupported store width");
        }
        n.store_data = sample.data;
        n.store_mask = sample.mask;
    }
    if (sample.aw && sample.w) n.lsu = StoreResp;
    if (s.aw_sent && s.w_sent && !s.bvalid) {
        if (!serial(s.w.addr)) ram.write(s.w.addr, s.store_data, s.store_mask);
        n.bvalid = true;
    }
    if (sample.b) {
        if (serial(s.w.addr)) uart += char(s.store_data);
        n.bvalid = n.aw_sent = n.w_sent = false;
        n.w.valid = true;
        n.lsu = Complete;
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
    else if (s.fence == Drain && s.fetch == Idle && arready) n.fence = Flush;
    else if (s.fence == Flush) {
        for (auto& line : lines) line.valid = false;
        n.fence = Open;
        n.flush_done = true;
    }

    switch (s.fetch) {
    case Idle:
        n.stale = false;
        if (!s.f.valid && s.fence == Open && !fence && !sample.redirect &&
            !(s.fetch_pc & 3) && !s.exception_pending) {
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
    } else if ((s.fetch_pc & 3) && !s.exception_pending) {
        n.f = decode(s.fetch_pc, 0, 0);
        n.exception_pending = true;
    } else if (if_data && ready && !s.stale && s.fence == Open) {
        n.f = decode(s.request, cfg.cache ? s.cache_data : sample.rdata, s.predicted);
        n.fetch_pc = s.predicted;
    }
    if (if_data && ready && (sample.redirect || fence || s.stale || s.fence != Open))
        ++stats.dropped;
}

void Core::tick() {
    if (reset.read()) {
        s = State{};
        for (auto& e : bp) e.valid = false;
        for (auto& line : lines) line.valid = false;
        status = 0x1800;
        tvec = epc = cause = 0;
        stats = {};
        uart.clear();
        ++counter; // Even reset edges increment mcycle in this RTL.
        return;
    }
    State n = s;
    auto& p = sample;
    p = {};
    p.fetch_pc = s.fetch_pc;
    p.prediction = predict(s.fetch_pc);
    p.if_state = s.fetch;
    p.stale = s.stale;
    p.fence_state = s.fence;
    p.fence_pending = s.fence_pending;
    p.grant = s.grant;
    p.owner = s.owner;
    p.cache_state = s.cache;
    p.lsu_state = s.lsu;
    const auto& w = s.w;
    const bool trap = w.valid && w.control();
    if (w.valid) {
        p.commit = 1;
        p.pc = w.pc;
        p.inst = w.inst;
        p.npc = w.op == Op::Trap ? tvec & ~3u : w.op == Op::Mret ? epc : w.next;
        p.ebreak = w.op == Op::Trap && w.cause == 3;
        p.mmio = w.memory() && !sram(w.addr);
        p.wen = w.write && w.rd() && w.op != Op::Trap;
        if (p.wen) {
            p.rd = w.rd();
            p.wdata = w.op == Op::Csr ? csr_read(w.inst >> 20) : w.result;
        }
        n.w.valid = false;
        n.lsu = Free;
    }

    // Newest producer wins. A pending load blocks even if older WB matches.
    auto operand = [&](unsigned reg, bool used) -> Word {
        if (!used || !reg || !s.d.valid) return 0;
        if (s.x.valid && s.x.write && s.x.rd() == reg) {
            if (s.x.op != Op::Load && s.x.op != Op::Csr) return s.x.result;
            p.raw_stall = 1;
        } else if (s.lsu != Free && !w.valid && w.write && w.rd() == reg) {
            p.raw_stall = 1;
        } else if (p.wen && p.rd == reg) return p.wdata;
        else return regs.at(reg);
        return 0;
    };
    const Word a = operand(s.d.rs1(), s.d.use1);
    const Word b = operand(s.d.rs2(), s.d.use2);
    p.x_ready = s.lsu == Free && !w.valid;
    p.x_valid = s.x.valid;
    if (p.x_valid) p.x_pc = s.x.pc;
    p.d_ready = (!s.x.valid || p.x_ready) && !p.raw_stall;
    p.d_valid = s.d.valid;
    if (p.d_valid) p.d_pc = s.d.pc;
    const bool issue = p.d_ready && p.d_valid;
    bool taken = false;
    const Slot result = execute(s.d, a, b, taken);
    const bool branch = issue && s.d.op == Op::Branch && (s.d.f3() & 6) != 2;
    const bool miss = branch && result.next != s.d.pred;
    const bool jump = issue && (s.d.op == Op::Jal || s.d.op == Op::Jalr);
    p.redirect = trap || miss || jump;
    if (p.redirect) p.target = trap ? p.npc : result.next;
    p.f_valid = s.f.valid && !p.redirect;
    if (p.f_valid) p.f_pc = s.f.pc;
    const bool hazard = p.f_valid && (s.f.inst == 0x73 || s.f.op == Op::Mret) &&
        ((s.d.valid && s.d.csr_write) || (s.x.valid && s.x.csr_write) || (w.valid && w.csr_write));
    p.f_ready = !p.redirect && !s.trap_pending && (!s.d.valid || p.d_ready) &&
                !hazard && !s.fence_pending;

    if (p.x_valid && p.x_ready) {
        n.w = s.x;
        n.w.valid = !s.x.memory();
        if (s.x.op == Op::Load) n.lsu = LoadAddr;
        if (s.x.op == Op::Store) n.lsu = StoreReq;
        n.x.valid = false;
    }
    if (trap) n.x.valid = false;
    else if (issue) n.x = result;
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
    const bool response_ready = s.fetch == Waiting && (!s.f.valid || p.f_ready);
    advance_bus(n, response_ready);
    advance_store(n);
    advance_fetch(n, response_ready);
    if (branch) train(result, taken);
    commit();
    s = n;
    ++counter;
    ++stats.cycles;
    stats.branches += branch;
    stats.taken += branch && taken;
    stats.mispred += miss;
    stats.jumps += jump;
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
