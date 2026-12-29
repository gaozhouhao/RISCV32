#pragma once
#include <array>
#include <cstdint>
#include <vector>

namespace rv {
using Word = uint32_t;
constexpr Word base = 0x80000000;
constexpr unsigned ram_bytes = 16 << 20;
constexpr unsigned reset_edges = 31;

struct Config {
    bool cache = false;
    bool split_store = false;  // accept AW one edge before W (external RAM)
    unsigned latency = 1;       // AR to first R, external RAM only
    unsigned lines = 4;         // 16 bytes/line
    unsigned predictors = 32;   // zero selects always fall-through
};

// Observations on the low phase before a rising edge. Payload fields on
// invalid transfers are zero. Architectural state is sampled after the edge.
struct Sample {
    Word fetch_pc{}, prediction{}, if_state{}, stale{}, fence_state{}, fence_pending{};
    Word grant{}, owner{}, cache_state{}, lsu_state{}, raw_stall{}, redirect{}, target{};
    Word f_valid{}, f_ready{}, f_pc{}, d_valid{}, d_ready{}, d_pc{};
    Word x_valid{}, x_ready{}, x_pc{}, commit{}, pc{}, inst{}, npc{}, ebreak{}, mmio{};
    Word wen{}, rd{}, wdata{}, ar{}, araddr{}, arlen{}, arsize{}, r{}, rdata{};
    Word aw{}, awaddr{}, awsize{}, w{}, data{}, mask{}, bvalid{}, bready{}, b{};
    std::array<Word, 16> regs{};
    Word mstatus{}, mtvec{}, mepc{}, mcause{}, mcycle{}, mcycleh{};
};

struct Stats {
    uint64_t cycles{}, retired{}, loads{}, stores{}, branches{}, taken{}, mispred{}, jumps{};
    uint64_t raw{}, decode_wait{}, redirects{}, hits{}, misses{}, dropped{};
};

// Little-endian flat image. Each simulator owns its own copy.
struct Memory {
    std::vector<Word> words;
    explicit Memory(const std::vector<Word>& image) : words(image) {}
    Word read(Word addr) const { return words.at((addr - base) >> 2); }
    void write(Word addr, Word data, Word lanes) {
        auto& dest = words.at((addr - base) >> 2);
        for (unsigned i = 0; i < 4; ++i) {
            if (!(lanes & (1u << i))) continue;
            Word mask = 0xffu << (8 * i);
            dest = (dest & ~mask) | (data & mask);
        }
    }
};

#ifdef LOCKSTEP
void rtl_init(const Config&, const std::vector<Word>&);
Sample rtl_step();
void rtl_finish();
#endif
} // namespace rv
