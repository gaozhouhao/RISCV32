#pragma once
#include "model.hpp"

namespace rv {
// A service reservation is made at AR or the later of AW and the first W. The core
// already limits the input buffers to one read burst and one write. Only
// timing is booked here. The backing RAM is accessed on the response edge.
struct MemoryPort {
    enum Row { Fixed, Hit, Empty, Conflict };
    struct Service {
        uint64_t delay; // first R or B, measured from acceptance
        uint64_t wait;  // channel contention including direction changes
        Row row;
    };

    static constexpr unsigned banks = 4, row_bytes = 2048;
    std::array<unsigned, banks> open{}; // page + 1, zero means closed
    uint64_t free_at{};
    bool last_write{};

    Service reserve(const Config& cfg, Word addr, bool write, unsigned beats, uint64_t now) {
        const unsigned base_delay = write ? cfg.write_latency : cfg.latency;
        if (!cfg.dram) return {base_delay, 0, Fixed};

        // Single non-interleaved channel, open-page policy. Aligned I-cache
        // and D-cache bursts each fit in a single bank and row.
        const unsigned page = (addr - base) / row_bytes;
        auto& active = open[page % banks];
        const Row event = !active ? Empty : active == page + 1 ? Hit : Conflict;
        active = page + 1;

        // Idle cycles already elapsed count towards bus turnaround.
        const bool turn = free_at && (write != last_write);
        const uint64_t earliest = free_at + (turn ? cfg.turnaround : 0);
        const uint64_t wait = earliest > now ? earliest - now : 0;
        uint64_t delay = wait + base_delay;
        if (event != Hit) delay += cfg.activate;
        if (event == Conflict) delay += cfg.precharge;
        free_at = now + delay + uint64_t(beats - 1) * cfg.beat_gap + 1;
        last_write = write;
        return {delay, wait, event};
    }
};
} // namespace rv
