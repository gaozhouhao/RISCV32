#pragma once
#include "model.hpp"

namespace rv {
// Blocking, physically indexed and tagged. Each set has four parallel tag
// comparators, one victim pointer and a 64-bit CPU-side access port.
class DCache {
public:
    static constexpr unsigned ways = 4, bytes = 64, beats = bytes / sizeof(Beat);
    struct Line {
        bool valid{}, dirty{};
        Word base_addr{};
        std::array<Beat, beats> data{};
    };
    struct Set {
        std::array<Line, ways> lines{};
        unsigned next{};
    };

    explicit DCache(unsigned mib) : sets((mib << 20) / (ways * bytes)) {}
    void reset() {
        for (auto& set : sets) {
            set.next = 0;
            for (auto& line : set.lines) line.valid = line.dirty = false;
        }
    }
    static Word aligned(Word addr) { return addr & ~Word(bytes - 1); }
    unsigned index(Word addr) const { return (addr / bytes) & (sets.size() - 1); }
    std::vector<Set> sets;
};

// Same 64-byte line representation. Tags and dirty bits have separate
// ports, and a single aligned 64-bit slice can transfer on each edge.
struct L1Data {
    static constexpr unsigned ways = 8, sets = 64;
    struct Set {
        std::array<DCache::Line, ways> lines{};
        unsigned next{};
    };
    std::array<Set, sets> array{};
    static unsigned index(Word addr) { return (addr / DCache::bytes) % sets; }
    void reset() {
        for (auto& set : array) {
            set.next = 0;
            for (auto& line : set.lines) line.valid = line.dirty = false;
        }
    }
};
} // namespace rv
