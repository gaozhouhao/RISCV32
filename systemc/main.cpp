#include "core.hpp"
#include "interval.hpp"
#include <charconv>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <stdexcept>

namespace {
using namespace rv;
struct Field { const char* name; Word Sample::*ptr; };
#define FIELD(x) {#x, &Sample::x}
constexpr Field fields[] = {
    FIELD(fetch_pc), FIELD(prediction), FIELD(if_state), FIELD(stale), FIELD(fence_state),
    FIELD(fence_pending), FIELD(grant), FIELD(owner), FIELD(cache_state), FIELD(lsu_state), FIELD(second_word),
    FIELD(raw_stall), FIELD(redirect), FIELD(target), FIELD(f_valid), FIELD(f_ready),
    FIELD(f_pc), FIELD(d_valid), FIELD(d_ready), FIELD(d_pc), FIELD(x_valid), FIELD(x_ready),
    FIELD(x_pc), FIELD(commit), FIELD(pc), FIELD(inst), FIELD(npc), FIELD(ebreak), FIELD(mmio),
    FIELD(wen), FIELD(rd), FIELD(wdata), FIELD(ar), FIELD(araddr), FIELD(arlen), FIELD(arsize), FIELD(r), FIELD(rdata),
    FIELD(aw), FIELD(awaddr), FIELD(awsize), FIELD(w), FIELD(data), FIELD(mask),
    FIELD(bvalid), FIELD(bready), FIELD(b), FIELD(mstatus), FIELD(mtvec),
    FIELD(mepc), FIELD(mcause), FIELD(mcycle), FIELD(mcycleh),
#ifdef NPC_RV64M
    FIELD(if_accept), FIELD(if_hit), FIELD(if_miss), FIELD(if_response), FIELD(if_pc), FIELD(if_drop),
    FIELD(dc_access), FIELD(dc_addr), FIELD(dc_hit), FIELD(dc_miss), FIELD(dc_done),
    FIELD(dc_wb), FIELD(dc_refill), FIELD(awlen), FIELD(wlast),
    FIELD(l1_active), FIELD(l1_retry), FIELD(l1_fill_beat), FIELD(l1_wb_beat),
    FIELD(l2_hit), FIELD(l2_miss), FIELD(l2_wb), FIELD(l2_refill), FIELD(l2_wb_probe),
    FIELD(if_data), FIELD(if_take),
    FIELD(br_resolve), FIELD(br_btb_hit), FIELD(br_mispred),
    FIELD(ghr), FIELD(resolved_ghr), FIELD(pht_index), FIELD(br_index), FIELD(br_taken), FIELD(br_pred_taken),
    FIELD(br_loop_used), FIELD(br_tage_taken), FIELD(bp_port_busy), FIELD(bp_port_stall),
    FIELD(bp_updates), FIELD(bp_merges), FIELD(bp_forward), FIELD(bp_conflict), FIELD(bp_writes),
    FIELD(bp_read_banks), FIELD(bp_write_banks), FIELD(bp_depths),
    FIELD(br_provider), FIELD(bp_override), FIELD(bp_bubble), FIELD(override_pc),
    FIELD(jal_resolve), FIELD(jal_btb_hit), FIELD(jalr_resolve),
    FIELD(mem_rd_delay), FIELD(mem_rd_wait), FIELD(mem_rd_row),
    FIELD(mem_wr_delay), FIELD(mem_wr_wait), FIELD(mem_wr_row),
    FIELD(ex_count), FIELD(full_stall), FIELD(div_stall), FIELD(mul_issue),
    FIELD(div_issue), FIELD(m_latency), FIELD(mul_done_pc), FIELD(div_done_pc),
#endif
};
#undef FIELD

bool compare(uint64_t cycle, const Sample& sc, const Sample& ref) {
    auto fail = [&](std::string name, Word a, Word b) {
        std::cerr << "Mismatch cycle=" << cycle << " field=" << name << std::hex
                  << " SC=0x" << a << " reference=0x" << b << " fetch=0x" << ref.fetch_pc
                  << " commit_pc=0x" << ref.pc << std::dec << '\n';
        return false;
    };
    for (auto f : fields)
        if (sc.*f.ptr != ref.*f.ptr) return fail(f.name, sc.*f.ptr, ref.*f.ptr);
    for (unsigned i = 0; i < register_count; ++i)
        if (sc.regs[i] != ref.regs[i])
            return fail("x" + std::to_string(i), sc.regs[i], ref.regs[i]);
    return true;
}

std::vector<Beat> read_image(const std::string& path, size_t capacity) {
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    auto size = file.tellg();
    if (size <= 0 || uint64_t(size) > capacity) throw std::runtime_error("invalid image: " + path);
    file.seekg(0);
    std::vector<Beat> image(rv64m ? (size_t(size) + 3) / 4 : capacity / 4);
    for (std::streamoff i = 0; i < size; ++i) {
        int byte = file.get();
        if (byte == EOF) throw std::runtime_error("short image read");
        image[i / 4] |= Beat(byte) << (8 * (i % 4));
    }
    return image;
}

template<class T = unsigned> T number(const char* arg) {
    T value;
    const char* end = arg + std::char_traits<char>::length(arg);
    auto result = std::from_chars(arg, end, value);
    if (result.ec != std::errc{} || result.ptr != end)
        throw std::runtime_error("invalid unsigned integer");
    return value;
}

void report(const Core& cpu, const char* verdict) {
    const Stats& s = cpu.stats;
#ifdef LOCKSTEP
    std::cout << "LOCKSTEP ";
#else
    if (!cpu.uart.empty()) std::cout << cpu.uart << '\n';
#endif
    std::cout << verdict << " cycles=" << s.cycles << " retired=" << s.retired
              << " IPC=" << std::fixed << std::setprecision(6) << double(s.retired) / s.cycles
              << " loads=" << s.loads << " stores=" << s.stores << " branches=" << s.branches
              << " taken=" << s.taken << " mispred=" << s.mispred << " jumps=" << s.jumps
              << " redirects=" << s.redirects << " raw=" << s.raw << " decode_wait=" << s.decode_wait
              << " hits=" << s.hits << " misses=" << s.misses << " dropped=" << s.dropped;
    if constexpr (rv64m)
        std::cout << " btb_hits=" << s.btb_hits << " btb_hit_mispred=" << s.btb_hit_mispred
                  << " jal=" << s.jal << " returns=" << s.returns
                  << " direction_misses=" << s.direction_misses
                  << " loop_uses=" << s.loop_uses << " loop_exits=" << s.loop_exits
                  << " loop_help=" << s.loop_help << " loop_hurt=" << s.loop_hurt
                  << " bp_conflicts=" << s.bp_conflicts << " bp_candidates=" << s.bp_candidates
                  << " bp_elided=" << s.bp_elided << " bp_merged=" << s.bp_merged
                  << " bp_forwarded=" << s.bp_forwarded << " bp_physical=" << s.bp_physical
                  << " bp_pending=" << s.bp_pending << " bp_occupancy=" << s.bp_occupancy
                  << " bp_port_stalls=" << s.bp_port_stalls
                  << " bp_overrides=" << s.bp_overrides << " bp_bubbles=" << s.bp_bubbles
                  << " jal_btb_hits=" << s.jal_btb_hits << " jal_redirects=" << s.jal_redirects
                  << " mul=" << s.multiplies << " div_rem=" << s.divides
                  << " full_stalls=" << s.full_stalls << " div_stalls=" << s.div_stalls
                  << " dc_hits=" << s.dc_hits << " dc_misses=" << s.dc_misses
                  << " dc_refills=" << s.dc_refills << " dc_writebacks=" << s.dc_writebacks
                  << " dc_busy=" << s.dc_busy
                  << " mem_reads=" << s.mem_reads << " mem_writes=" << s.mem_writes
                  << " mem_wait=" << s.mem_wait << " row_hits=" << s.row_hits
                  << " row_empty=" << s.row_empty << " row_conflicts=" << s.row_conflicts;
    if (s.l1_active)
        std::cout << " l1_active=" << s.l1_active << " l2_hits=" << s.l2_hits
                  << " l2_misses=" << s.l2_misses << " l2_refills=" << s.l2_refills
                  << " l2_writebacks=" << s.l2_writebacks << " l2_wb_hits=" << s.l2_wb_hits
                  << " l2_wb_misses=" << s.l2_wb_misses;
    report_rob(std::cout, s.rob, {}, s.rob.peak);
    std::cout << " a0=" << cpu.sample.regs[10] << '\n';
}
} // namespace

int sc_main(int argc, char** argv) try {
    using namespace rv;
    using namespace sc_core;
    Config cfg;
    auto select_predictor = [&](Predictor kind) {
        if (cfg.predictor != Predictor::Btb && cfg.predictor != kind)
            throw std::runtime_error("choose one direction predictor");
        cfg.predictor = kind;
    };
#ifdef REF_YSYXSOC
    cfg.cache = true;
#endif
    uint64_t limit = 10000000;
    bool roi = false, explicit_size = false, wbuf_set = false;
    bool check_shadow = false;
    Interval monitor;
    bool read_set = false, write_set = false, row_options = false;
    std::string path, trace;
    for (int i = 1; i < argc; ++i) {
        std::string key = argv[i];
        if (key == "--cache") cfg.cache = true;
        else if (key == "--split-store") cfg.split_store = true;
        else if (rv64m && key == "--ysyx-icache") cfg.cache = cfg.ysyx_icache = true;
        else if (rv64m && key == "--roi") roi = true;
        else if (rv64m && key == "--rob-commit") cfg.rob_commit = true;
        else if (rv64m && key == "--shadow-rob") cfg.shadow_rob = true;
        else if (rv64m && key == "--check-shadow-rob") cfg.shadow_rob = check_shadow = true;
        else if (rv64m && key == "--rob-wb" && i+1 < argc) {
            cfg.rob_wb_ports = number(argv[++i]);
            if (!cfg.rob_wb_ports || cfg.rob_wb_ports > 3)
                throw std::runtime_error("--rob-wb requires 1, 2 or 3 data write ports");
        } else if (rv64m && key == "--no-jal-btb") cfg.jal_btb = false;
        else if (rv64m && key == "--gshare") select_predictor(Predictor::Gshare);
        else if (rv64m && (key == "--ghr" || key == "--pht") && i + 1 < argc) {
            select_predictor(Predictor::Gshare);
            (key == "--ghr" ? cfg.history_bits : cfg.pht_entries) = number(argv[++i]);
        } else if (rv64m && (key == "--tage" || key == "--tournament") && i + 1 < argc) {
            select_predictor(key == "--tage" ? Predictor::Tage : Predictor::Tournament);
            cfg.predictor_kib = number(argv[++i]);
        } else if (rv64m && key == "--bp-late") cfg.late_prediction = true;
        else if (rv64m && key == "--loop" && i + 1 < argc) {
            cfg.loop_entries = number(argv[++i]);
            if (!cfg.loop_entries || cfg.loop_entries > 256 || (cfg.loop_entries & (cfg.loop_entries - 1)))
                throw std::runtime_error("--loop requires a power of two from 1 to 256");
        } else if (rv64m && key == "--bp-1rw") cfg.shared_direction_port = true;
        else if (rv64m && key == "--bp-banks" && i + 1 < argc) {
            cfg.bp_banks = number(argv[++i]);
            if (!cfg.bp_banks || cfg.bp_banks > 16 || (cfg.bp_banks & (cfg.bp_banks - 1)))
                throw std::runtime_error("--bp-banks must be a power of two from 1 to 16");
        } else if (rv64m && key == "--bp-wbuf" && i + 1 < argc) {
            cfg.bp_wbuf = number(argv[++i]);
            wbuf_set = true;
            if (cfg.bp_wbuf > TagePorts::max_depth)
                throw std::runtime_error("--bp-wbuf must be between 0 and 8");
        } else if (rv64m && key == "--bp-no-elide") cfg.bp_no_elide = true;
        else if (rv64m && key == "--bp-row-banks") cfg.bp_row_banks = true;
        else if (rv64m && key == "--bp-xor-banks") cfg.bp_xor_banks = true;
        else if (rv64m && key == "--dcache") cfg.dcache_mib = 4;
        else if (rv64m && key == "--l1d") cfg.l1d = true;
        else if (rv64m && key == "--l1d-blocking") cfg.l1d = cfg.l1_blocking = true;
        else if (rv64m && key == "--dcache-mib" && i + 1 < argc) {
            cfg.dcache_mib = number(argv[++i]);
            explicit_size = true;
        }
        else if (rv64m && key == "--dc-latency" && i + 1 < argc) cfg.dc_latency = number(argv[++i]);
        else if (rv64m && key == "--ram-mib" && i + 1 < argc) cfg.ram_mib = number(argv[++i]);
        else if (rv64m && key == "--memory" && i + 1 < argc) {
            std::string mode = argv[++i];
            if (mode != "dram" && mode != "fixed")
                throw std::runtime_error("--memory expects fixed or dram");
            cfg.dram = mode == "dram";
        } else if (key == "--latency" && i + 1 < argc) {
            cfg.latency = number(argv[++i]);
            read_set = true;
        } else if (rv64m && key == "--write-latency" && i + 1 < argc) {
            cfg.write_latency = number(argv[++i]);
            write_set = true;
        } else if (rv64m && key == "--beat-gap" && i + 1 < argc) {
            cfg.beat_gap = number(argv[++i]);
        } else if (rv64m && (key == "--activate" || key == "--precharge" ||
                             key == "--turnaround") && i + 1 < argc) {
            const unsigned cycles = number(argv[++i]);
            row_options = true;
            if (key == "--activate") cfg.activate = cycles;
            if (key == "--precharge") cfg.precharge = cycles;
            if (key == "--turnaround") cfg.turnaround = cycles;
        } else if (key == "--lines" && i + 1 < argc) cfg.lines = number(argv[++i]);
        else if (key == "--bp" && i + 1 < argc) cfg.predictors = number(argv[++i]);
        else if (key == "--max" && i + 1 < argc) limit = number<uint64_t>(argv[++i]);
        else if (key == "--trace" && i + 1 < argc) trace = argv[++i];
        else if (key[0] != '-' && path.empty()) path = key;
        else throw std::runtime_error("unknown or incomplete argument: " + key);
    }
    if (cfg.l1d && !cfg.dcache_mib) {
        if (explicit_size) throw std::runtime_error("--l1d requires a nonzero L2 size");
        cfg.dcache_mib = 4;
    }
    if (cfg.predictor != Predictor::Btb && !cfg.predictors)
        throw std::runtime_error("direction prediction requires a nonzero BTB");
    if (cfg.predictor == Predictor::Tage || cfg.predictor == Predictor::Tournament) {
        const unsigned k = cfg.predictor_kib;
        if (!k || k > 8 || (k & (k - 1)))
            throw std::runtime_error("predictor budget must be 1, 2, 4 or 8 KiB");
        cfg.history_bits = cfg.predictor == Predictor::Tage ? 32 : (k <= 2 ? 12 : 16);
    } else if (cfg.late_prediction) {
        throw std::runtime_error("--bp-late requires --tage or --tournament");
    }
    if ((cfg.loop_entries || cfg.shared_direction_port) && cfg.predictor != Predictor::Tage)
        throw std::runtime_error("--loop and --bp-1rw require --tage");
    if (cfg.bp_banks && (cfg.predictor != Predictor::Tage || cfg.shared_direction_port))
        throw std::runtime_error("--bp-banks requires --tage and conflicts with --bp-1rw");
    if (cfg.bp_row_banks && cfg.bp_xor_banks)
        throw std::runtime_error("choose either row or XOR interleaving");
    if ((wbuf_set || cfg.bp_no_elide || cfg.bp_row_banks || cfg.bp_xor_banks) && !cfg.bp_banks)
        throw std::runtime_error("buffer and banking options require --bp-banks");
    if (cfg.write_ports() && cfg.shadow_rob)
        throw std::runtime_error("--rob-wb/--rob-commit and shadow ROB modes are mutually exclusive");
    if (cfg.history_bits > 32)
        throw std::runtime_error("--ghr must be between 0 and 32");
    if (cfg.pht_entries < 2 || cfg.pht_entries > 65536 || (cfg.pht_entries & (cfg.pht_entries - 1)))
        throw std::runtime_error("--pht must be a power of two between 2 and 65536");
    if (!cfg.ram_mib || cfg.ram_mib > 2048)
        throw std::runtime_error("--ram-mib must be between 1 and 2048");
    if ((cfg.dcache_mib & (cfg.dcache_mib - 1)) || cfg.dcache_mib > 64)
        throw std::runtime_error("--dcache-mib must be 0 or a power of two up to 64");
    if (cfg.dc_latency < 2 || (!cfg.dcache_mib && cfg.dc_latency != 8))
        throw std::runtime_error("--dc-latency requires a D-cache and at least 2 cycles");
    if (cfg.dram) {
        if (!read_set) cfg.latency = 40;
        if (!write_set) cfg.write_latency = 40;
    }
    if (row_options && !cfg.dram)
        throw std::runtime_error("row timing options require --memory dram");
    if (cfg.ysyx_icache && cfg.lines != 4)
        throw std::runtime_error("--ysyx-icache uses exactly 4 lines");
    if (!cfg.latency || !cfg.write_latency || !cfg.beat_gap)
        throw std::runtime_error("read/write latency and beat gap must be positive");
    if (path.empty() || !limit || !cfg.lines ||
        (!cfg.cache && (cfg.lines != 4 || (!cfg.dcache_mib && cfg.beat_gap != 1) ||
                        (!rv64m && (cfg.split_store || cfg.latency != 1)))))
        throw std::runtime_error(rv64m ?
            "usage: IMAGE.bin [--cache | --ysyx-icache] [--lines N] [--memory fixed|dram] "
            "[--l1d | --l1d-blocking] [--dcache | --dcache-mib N] [--dc-latency N] [--ram-mib N] [--roi] "
            "[--shadow-rob | --check-shadow-rob | [--rob-commit] [--rob-wb N]] "
            "[--latency N] [--write-latency N] [--beat-gap N] [--split-store] "
            "[--activate N --precharge N --turnaround N] [--bp N] [--no-jal-btb] "
            "[--gshare] [--ghr N] [--pht N] [--tage KiB | --tournament KiB] [--bp-late] [--loop N] [--bp-1rw] "
            "[--bp-banks N --bp-wbuf D [--bp-no-elide] [--bp-row-banks | --bp-xor-banks]] "
            "[--max N] [--trace FILE]" :
            "usage: IMAGE.bin [--cache --latency N --lines N --split-store] [--bp N] [--max N] [--trace FILE]");
#ifdef LOCKSTEP
    if (cfg.predictors != 32 || cfg.lines != 4)
        throw std::runtime_error("lockstep requires 32 predictors and 4 cache lines");
#ifdef REF_NPC
    if (cfg.cache) throw std::runtime_error("use the cache reference binary");
#endif
#endif
    auto image = read_image(path, size_t(cfg.ram_mib) << 20);
    std::ofstream csv;
    if (!trace.empty()) {
        if (std::filesystem::exists(trace) && std::filesystem::equivalent(trace, path))
            throw std::runtime_error("trace path aliases the input image");
        csv.exceptions(std::ios::badbit | std::ios::failbit);
        csv.open(trace);
        csv << "cycle";
        for (auto field : fields) csv << ',' << field.name;
        if (cfg.uses_rob())
            csv << ",rob_head,rob_tail,rob_count,rob_valid,rob_done,rob_alloc,rob_issue,"
                   "rob_complete,rob_retire,rob_squash,rob_alloc_inst,rob_alloc_rd";
        if (cfg.write_ports())
            csv << ",wb_request,wb_grant,wb_denied,wb_x_blocked";
        if (cfg.rob_commit) csv << ",rob_lsu_start,rob_store_write";
        csv << '\n';
    }
#ifdef LOCKSTEP
    rtl_init(cfg, image);
#endif
    const sc_time period(rv64m ? 1 : 2, SC_NS);
    sc_clock clock("clock", period);
    sc_signal<bool> reset("reset", true);
    Core cpu("core", cfg, image);
    cpu.clk(clock);
    cpu.reset(reset);
    std::unique_ptr<Core> reference;
    if (check_shadow) {
        auto baseline = cfg;
        baseline.shadow_rob = false;
        reference = std::make_unique<Core>("unobserved", baseline, image);
        reference->clk(clock);
        reference->reset(reset);
    }
    sc_start(period * reset_edges);
    reset.write(false);
    for (uint64_t cycle = 1; cycle <= limit; ++cycle) {
        sc_start(period);
        const Sample& p = cpu.sample;
        if (reference) {
            const auto& q = reference->sample;
            if (!compare(cycle, p, q)) return 3;
            if (p.raw_load != q.raw_load || p.raw_md != q.raw_md || p.lsu_busy != q.lsu_busy ||
                p.dc_lookup != q.dc_lookup || p.ic_refill != q.ic_refill)
                throw std::logic_error("interval signals differ at cycle " + std::to_string(cycle));
        }
        if (roi) monitor.observe(p, cpu.stats);
        if (csv.is_open()) {
            csv << cycle;
            for (auto field : fields) csv << ',' << p.*field.ptr;
            if (cfg.uses_rob()) {
                const auto& r = cpu.reorder_buffer();
                const auto& e = r.edge();
                csv << ',' << r.head() << ',' << r.tail() << ',' << r.size()
                    << ',' << r.valid() << ',' << r.done() << ',' << e.alloc << ',' << e.issue
                    << ',' << e.complete << ',' << e.retire << ',' << e.squash
                    << ',' << e.alloc_inst << ',' << e.alloc_rd;
                if (cfg.write_ports())
                    csv << ',' << e.request << ',' << e.grant << ',' << e.denied << ',' << e.x_blocked;
                if (cfg.rob_commit) csv << ',' << e.lsu_start << ',' << e.store_write;
            }
            csv << '\n';
        }
#ifdef LOCKSTEP
        if (!compare(cycle, p, rtl_step())) {
            rtl_finish();
            return 3;
        }
#endif
        if (p.ebreak) {
#ifdef LOCKSTEP
            rtl_finish();
#endif
            if (reference && cpu.uart != reference->uart)
                throw std::logic_error("shadow comparison UART mismatch");
            if (cfg.uses_rob() && (cpu.reorder_buffer().size() || cpu.stats.rob.checked != cpu.stats.retired))
                throw std::logic_error("ROB did not drain at exit");
            if (roi && !p.regs[10]) monitor.report(std::cout);
            report(cpu, p.regs[10] ? "BAD_TRAP" : "PASS");
            return p.regs[10] ? 1 : 0;
        }
    }
#ifdef LOCKSTEP
    rtl_finish();
#endif
    report(cpu, "TIMEOUT");
    return 2;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 4;
}
