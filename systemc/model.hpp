#pragma once
#include <array>
#include <cstdint>
#include <vector>
#include <type_traits>

namespace rv {
// XLEN is independent of the 32-bit instruction and AXI beat widths.
using Beat = uint32_t;
#ifdef NPC_RV64
using Word = uint64_t;
#else
using Word = uint32_t;
#endif
using Signed = std::make_signed_t<Word>;
constexpr bool rv64 = sizeof(Word) == 8;
#ifdef NPC_RV64M
constexpr bool rv64m = true;
static_assert(rv64);
#else
constexpr bool rv64m = false;
#endif
constexpr unsigned register_count = rv64 ? 32 : 16;
constexpr Word base = 0x80000000;
constexpr unsigned ram_bytes = 16 << 20;
constexpr unsigned reset_edges = 31;

enum class Op { Alu, Imm, Lui, Auipc, Jal, Jalr, Branch, Load, Store,
                Mul, Div, Csr, Mret, FenceI, Trap, Nop };

enum class Predictor { Btb, Gshare, Tournament, Tage };

struct Config {
    bool shadow_rob = false;
    bool rob_commit = false;
    unsigned rob_wb_ports{};
    unsigned write_ports() const { return rob_commit && !rob_wb_ports ? 2 : rob_wb_ports; }
    bool uses_rob() const { return shadow_rob || write_ports(); }
    bool cache = false;
    bool l1d = false; // 32 KiB pipelined L1 in front of the MiB cache
    bool l1_blocking = false; // comparison with a single issued request
    bool ysyx_icache = false;  // IDLE only accepts requests, RESP only responds
    unsigned ram_mib = ram_bytes >> 20, dcache_mib = 0, dc_latency = 8;
    bool dram = false;         // serialize reads/writes and track open rows
    unsigned write_latency = 2, beat_gap = 1;
    unsigned activate = 20, precharge = 20, turnaround = 2;
    bool split_store = false;  // accept AW one edge before W (external RAM)
    unsigned latency = 1;       // AR to first R, external RAM only
    unsigned lines = 4;         // 16 bytes/line
    bool jal_btb = rv64m;       // share the conditional BTB with direct jumps
    Predictor predictor = Predictor::Btb;
    unsigned predictor_kib{};
    bool late_prediction = false;
    unsigned loop_entries{};
    bool shared_direction_port = false;
    unsigned bp_banks{}, bp_wbuf{}; // 0 banks = independent direction read/write
    bool bp_no_elide{}, bp_row_banks{}, bp_xor_banks{};
    unsigned history_bits = 8, pht_entries = 4096;
    unsigned predictors = rv64m ? 512 : 32;   // zero selects always fall-through
};

// Observations on the low phase before a rising edge. Payload fields on
// invalid transfers are zero. Architectural state is sampled after the edge.
struct Sample {
    Word fetch_pc{}, prediction{}, if_state{}, stale{}, fence_state{}, fence_pending{};
    Word grant{}, owner{}, cache_state{}, lsu_state{}, second_word{}, raw_stall{}, redirect{}, target{};
    Word f_valid{}, f_ready{}, f_pc{}, d_valid{}, d_ready{}, d_pc{};
    Word x_valid{}, x_ready{}, x_pc{}, commit{}, pc{}, inst{}, npc{}, ebreak{}, mmio{};
    Word wen{}, rd{}, wdata{}, ar{}, araddr{}, arlen{}, arsize{}, r{}, rdata{};
    Word aw{}, awaddr{}, awsize{}, w{}, data{}, mask{}, bvalid{}, bready{}, b{};
    Word if_accept{}, if_hit{}, if_miss{}, if_response{}, if_pc{}, if_drop{};
    // Passive interval observations. No feedback to execution.
    bool raw_load{}, raw_md{}, lsu_busy{}, dc_lookup{}, ic_refill{};
    Word dc_access{}, dc_addr{}, dc_hit{}, dc_miss{}, dc_done{}, dc_wb{}, dc_refill{};
    Word l1_active{}, l1_retry{}, l1_fill_beat{}, l1_wb_beat{};
    Word l2_hit{}, l2_miss{}, l2_wb{}, l2_refill{}, l2_wb_probe{};
    Word awlen{}, wlast{};
    Word if_data{}, if_take{};
    Word br_resolve{}, br_btb_hit{}, br_mispred{};
    Word ghr{}, resolved_ghr{}, pht_index{}, br_index{}, br_taken{}, br_pred_taken{};
    Word br_loop_used{}, br_tage_taken{}, bp_port_busy{}, bp_port_stall{};
    Word bp_updates{}, bp_merges{}, bp_forward{}, bp_conflict{}, bp_writes{};
    Word bp_read_banks{}, bp_write_banks{}, bp_depths{};
    Word br_provider{}, bp_override{}, bp_bubble{}, override_pc{};
    Word jal_resolve{}, jal_btb_hit{}, jalr_resolve{};
    Word mem_rd_delay{}, mem_rd_wait{}, mem_rd_row{};
    Word mem_wr_delay{}, mem_wr_wait{}, mem_wr_row{};
    Word ex_count{}, full_stall{}, div_stall{}, mul_issue{}, div_issue{}, m_latency{};
    Word mul_done_pc{}, div_done_pc{};
    std::array<Word, register_count> regs{};
    Word mstatus{}, mtvec{}, mepc{}, mcause{}, mcycle{}, mcycleh{};
};

struct RobStats {
    uint64_t allocated{}, completed{}, checked{}, squashed{}, occupancy{};
    uint64_t head_wait{}, younger_ready{}, full{};
    unsigned live{}, peak{};
    unsigned ports{}, pending{};
    bool head_commit{};
    uint64_t direct{}, detached_raw{}, full_stalls{}, ordered_stalls{};
    std::array<uint64_t, 5> arrivals{}; // ALU, MUL, DIV, LSU (or CSR)
    uint64_t produced{}, writes{}, deferrals{}, conflicts{}, x_blocked{};
};

struct Stats {
    RobStats rob;
    uint64_t cycles{}, retired{}, loads{}, stores{}, branches{}, taken{}, mispred{}, jumps{};
    uint64_t btb_hits{}, btb_hit_mispred{}, jal{}, returns{};
    uint64_t loop_uses{}, loop_exits{}, loop_help{}, loop_hurt{}, bp_port_stalls{};
    uint64_t bp_conflicts{}, bp_candidates{}, bp_elided{}, bp_merged{}, bp_forwarded{};
    uint64_t bp_physical{}, bp_pending{}, bp_occupancy{};
    uint64_t direction_misses{}, bp_overrides{}, bp_bubbles{};
    uint64_t jal_btb_hits{}, jal_redirects{};
    uint64_t raw{}, decode_wait{}, redirects{}, hits{}, misses{}, dropped{};
    uint64_t dc_hits{}, dc_misses{}, dc_writebacks{}, dc_refills{}, dc_busy{};
    uint64_t l1_active{}, l2_hits{}, l2_misses{}, l2_writebacks{}, l2_refills{};
    uint64_t l2_wb_hits{}, l2_wb_misses{};
    uint64_t mem_reads{}, mem_writes{}, mem_wait{};
    uint64_t row_hits{}, row_empty{}, row_conflicts{};
    uint64_t multiplies{}, divides{}, full_stalls{}, div_stalls{};
};

// Little-endian flat image. Each simulator owns its own copy.
struct Memory {
    std::vector<Beat> words;
    explicit Memory(const std::vector<Beat>& image) : words(image) {}
    Beat read(Word addr) const { return words.at((addr - base) >> 2); }
    void write(Word addr, Beat data, Beat lanes) {
        auto& dest = words.at((addr - base) >> 2);
        for (unsigned i = 0; i < 4; ++i) {
            if (!(lanes & (1u << i))) continue;
            Beat mask = 0xffu << (8 * i);
            dest = (dest & ~mask) | (data & mask);
        }
    }
};

#ifdef LOCKSTEP
void rtl_init(const Config&, const std::vector<Beat>&);
Sample rtl_step();
void rtl_finish();
#endif
} // namespace rv
