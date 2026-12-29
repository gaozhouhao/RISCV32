// Only the lockstep test runners link against Verilator.
#include "model.hpp"
#include "Vcpu.h"
#include "Vcpu__Dpi.h"
#include "Vcpu_AXI_IF.h"
#include "Vcpu___024root.h"
#include <memory>
#include <stdexcept>

namespace {
using rv::Word;
std::unique_ptr<rv::Memory> mem;
std::unique_ptr<Vcpu> dut;

#ifdef REF_YSYXSOC
// Stand-in for external SoC devices. There is one outstanding burst.
// This responder is driven only by the DUT's external pins.
struct Responder {
    bool split_store{}, aw_seen{};
    unsigned latency{}, countdown{}, beats{}, write_wait{};
    Word address{}, dest{}, value{}, lanes{};

    void drive(Vcpu& t) const {
        t.io_master_arready = !beats;
        t.io_master_rvalid = beats && !countdown;
        t.io_master_rlast = beats == 1;
        t.io_master_rdata = t.io_master_rvalid ? mem->read(address) : 0;
        t.io_master_awready = !aw_seen && !write_wait;
        t.io_master_wready = !write_wait && (!split_store || aw_seen);
        t.io_master_bvalid = write_wait == 1;
    }
    void sample(const Vcpu& t) {
        if (t.io_master_arvalid && t.io_master_arready) {
            address = t.io_master_araddr;
            beats = 1 + t.io_master_arlen;
            countdown = latency - 1;
        } else if (countdown) --countdown;
        else if (t.io_master_rvalid && t.io_master_rready) {
            --beats;
            address += 4;
        }
        if (t.io_master_awvalid && t.io_master_awready) {
            aw_seen = true;
            dest = t.io_master_awaddr;
        }
        if (t.io_master_wvalid && t.io_master_wready) {
            if (!aw_seen) throw std::runtime_error("unexpected W before AW");
            aw_seen = false;
            value = t.io_master_wdata;
            lanes = t.io_master_wstrb;
            write_wait = 2;
        } else if (write_wait == 2) {
            if ((dest >> 12) != 0x10000) mem->write(dest, value, lanes);
            --write_wait;
        } else if (t.io_master_bvalid && t.io_master_bready) write_wait = 0;
    }
} bus;
#endif
} // namespace

extern "C" void get_inst(int) {}
extern "C" void perf_event(int) {}
extern "C" unsigned pmem_read(unsigned offset) { return mem->read(rv::base + offset); }
extern "C" void pmem_write(unsigned addr, unsigned data, char mask) {
    mem->write(addr, data, mask);
}

namespace rv {
void rtl_init(const Config& cfg, const std::vector<Beat>& image) {
    mem = std::make_unique<Memory>(image);
    Verilated::threadContextp()->threads(1);
    dut = std::make_unique<Vcpu>();
#ifdef REF_YSYXSOC
    bus.latency = cfg.latency;
    bus.split_store = cfg.split_store;
    bus.drive(*dut);
#endif
    dut->reset = 1;
    for (unsigned i = 0; i < reset_edges; ++i) {
        dut->clock = 0;
        dut->eval();
        dut->clock = 1;
        dut->eval();
    }
    dut->reset = 0;
}

Sample rtl_step() {
    auto& t = *dut;
#ifdef REF_YSYXSOC
    bus.drive(t);
#endif
    t.clock = 0;
    t.eval();
    const auto& root = *t.rootp;
    const auto& axi = *root.__PVT__ysyx_25120302__DOT__axi_arb;
#define SIG(name) root.ysyx_25120302__DOT__##name
    Sample p;
    p.fetch_pc = SIG(ifu__DOT__fetch_pc);
    p.prediction = SIG(bp_ifu_pred_pc);
    p.if_state = SIG(ifu__DOT__axi_state);
    p.stale = SIG(ifu__DOT__outstanding_stale);
    p.fence_state = SIG(ifu__DOT__fencei_state);
    p.fence_pending = SIG(idu__DOT__fence_pending);
    p.grant = SIG(arbiter__DOT__read_grant);
    p.owner = SIG(arbiter__DOT__read_owner);
#ifdef REF_YSYXSOC
    p.cache_state = SIG(icache__DOT__state);
    bus.sample(t);
#endif
    p.lsu_state = SIG(lsu__DOT__lsu_state);
#ifdef NPC_RV64
    p.second_word = SIG(lsu__DOT__second_word);
#endif
    p.raw_stall = SIG(exu__DOT__raw_stall);
    p.redirect = SIG(idu_redirect_fire);
    if (p.redirect) p.target = SIG(idu_redirect_pc);
    p.f_valid = SIG(ifu_to_idu_valid);
    p.f_ready = SIG(idu_to_ifu_ready);
    if (p.f_valid) p.f_pc = SIG(ifu_pc);
    p.d_valid = SIG(idu_to_exu_valid);
    p.d_ready = SIG(exu_to_idu_ready);
    if (p.d_valid) p.d_pc = SIG(idu_pc);
    p.x_valid = SIG(exu_to_lsu_valid);
    p.x_ready = SIG(lsu_to_exu_ready);
    if (p.x_valid) p.x_pc = SIG(exu_pc);
    p.commit = SIG(wbu_commit_fire);
    if (p.commit) {
        p.pc = SIG(wbu_commit_pc);
        p.inst = SIG(wbu_commit_inst);
        p.npc = SIG(wbu_commit_npc);
        p.ebreak = SIG(wbu_commit_ebreak);
        p.mmio = SIG(wbu_commit_skip_ref);
        p.wen = SIG(wbu_commit_wen);
        if (p.wen) {
            p.rd = SIG(wbu_commit_rd);
            p.wdata = SIG(wbu_commit_wdata);
        }
    }
    p.ar = axi.arvalid && axi.arready;
    if (p.ar) {
        p.araddr = axi.araddr;
        p.arlen = axi.arlen;
        p.arsize = axi.arsize;
    }
    p.r = axi.rvalid && axi.rready;
    if (p.r) p.rdata = axi.rdata;
    p.aw = axi.awvalid && axi.awready;
    if (p.aw) {
        p.awaddr = axi.awaddr;
        p.awsize = t.io_master_awsize;
    }
    p.w = axi.wvalid && axi.wready;
    if (p.w) {
        p.data = axi.wdata;
        p.mask = axi.wstrb;
    }
    p.bvalid = axi.bvalid;
    p.bready = axi.bready;
    p.b = p.bvalid && p.bready;
    t.clock = 1;
    t.eval();
    for (unsigned i = 0; i < register_count; ++i) p.regs[i] = SIG(wbu__DOT__rf)[i];
    p.mstatus = SIG(wbu__DOT__csr__DOT__mstatus);
    p.mtvec = SIG(wbu__DOT__csr__DOT__mtvec);
    p.mepc = SIG(wbu__DOT__csr__DOT__mepc);
    p.mcause = SIG(wbu__DOT__csr__DOT__mcause);
    p.mcycle = SIG(wbu__DOT__csr__DOT__mcycle);
    p.mcycleh = SIG(wbu__DOT__csr__DOT__mcycleh);
#ifdef NPC_RV64
    p.mcycle |= p.mcycleh << 32;
#endif
#undef SIG
    return p;
}

void rtl_finish() {
    dut->final();
    dut.reset();
}
} // namespace rv
