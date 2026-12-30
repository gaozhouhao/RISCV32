#pragma once
#include "model.hpp"
#include <algorithm>
#include <cassert>

namespace rv {
// Bimodal and four tagged tables. Each table has one query, one training
// input and at most one physical write per cycle. A Cell is a masked
// subword of a row, never a request for a second SRAM read at resolution.
class TagePorts {
public:
    static constexpr unsigned tables = 5, max_depth = 8;
    struct Entry {
        uint8_t tag{}, counter{}, useful{};
        bool valid{};
        bool operator==(const Entry& rhs) const {
            return tag == rhs.tag && counter == rhs.counter &&
                   useful == rhs.useful && valid == rhs.valid;
        }
    };
    struct Cell {
        uint16_t index{};
        Entry data;
    };
    struct Snapshot {
        std::array<Cell, tables> cells{};
        unsigned forwards{};
    };
    struct Writes {
        std::array<Cell, tables> cells{};
        unsigned mask{}, unchanged{};
        void add(unsigned t, const Snapshot& before, Entry data) {
            const auto& old = before.cells[t];
            cells[t] = {old.index, data};
            mask |= 1u << t;
            if (old.data == data) unchanged |= 1u << t;
        }
        // Broadcast to outstanding requests, including a simultaneous
        // accepted fetch. Only the training copy changes, not the prediction.
        void bypass(Snapshot& dst) const {
            for (unsigned t = 0; t < tables; ++t)
                if ((mask & (1u << t)) && dst.cells[t].index == cells[t].index)
                    dst.cells[t].data = cells[t].data;
        }
    };
    struct Plan {
        unsigned conflicts{}, merged{}, issue{};
        bool blocked{};
        std::array<unsigned, tables> slot{};
    };

private:
    struct Table {
        std::vector<Entry> ram;
        std::array<Cell, max_depth> fifo{};
        unsigned used{};
        unsigned find(unsigned index) const {
            for (unsigned i = 0; i < used; ++i)
                if (fifo[i].index == index) return i;
            return used;
        }
    };
    std::array<Table, tables> storage;
    unsigned banks, depth, pending{};
    bool elide, by_row;
    unsigned tagged_shift, xor_shift;

    unsigned bank(unsigned t, unsigned index) const {
        const unsigned shift = by_row ? (t ? tagged_shift : 4) : 0;
        if (xor_shift) index ^= index >> xor_shift;
        return (index >> shift) & (banks - 1);
    }

public:
    explicit TagePorts(const Config& cfg)
        : banks(cfg.bp_banks), depth(cfg.bp_wbuf), elide(banks && !cfg.bp_no_elide),
          by_row(cfg.bp_row_banks), tagged_shift(cfg.predictor_kib == 1 ? 0 : 1),
          xor_shift(cfg.bp_xor_banks && banks ? __builtin_ctz(banks) : 0) {
        if (cfg.predictor == Predictor::Tage) {
            for (unsigned t = 0; t < tables; ++t)
                storage[t].ram.resize((t ? 128 : 512)*cfg.predictor_kib);
        }
        reset();
    }
    void reset() {
        pending = 0;
        for (unsigned t = 0; t < tables; ++t) {
            auto& a = storage[t];
            a.used = 0;
            std::fill(a.ram.begin(), a.ram.end(), t ? Entry{} : Entry{0,1,0,false});
        }
    }
    // The caller samples before writing. A forwarded query conservatively
    // reserves its read bank too, so no combinational CAM-to-enable path.
    const Entry& read(unsigned t, unsigned index, Snapshot& out) const {
        const auto& a = storage[t];
        const unsigned i = a.find(index);
        if (i != a.used) out.forwards |= 1u << t;
        out.cells[t] = {uint16_t(index), i == a.used ? a.ram[index] : a.fifo[i].data};
        return out.cells[t].data;
    }

    // Preview the whole request. A blocked fetch consumes no banks, so
    // every table can then drain its head without a partial acceptance.
    Plan plan(const Snapshot& query, const Writes& w) const {
        Plan p;
        p.issue = w.mask & ~(elide ? w.unchanged : 0u);
        if (!banks || !(pending || p.issue)) return p;
        for (unsigned t = 0; t < tables; ++t) {
            const auto& a = storage[t];
            const unsigned bit = 1u << t;
            const bool incoming = p.issue & bit;
            if (!a.used && !incoming) continue;
            if (incoming) {
                p.slot[t] = a.find(w.cells[t].index);
                if (p.slot[t] < a.used) p.merged |= bit;
            }
            const auto& head = a.used ? a.fifo[0] : w.cells[t];
            if (bank(t, head.index) != bank(t, query.cells[t].index)) continue;
            p.conflicts |= bit;
            if (incoming && !(p.merged & bit) && a.used == depth) p.blocked = true;
        }
        return p;
    }

    void clock(const Snapshot& query, const Writes& w, const Plan& p, Sample& s, Stats& stats) {
        const bool read = s.if_accept;
        assert(!read || !p.blocked);
        s.bp_updates = p.issue;
        s.bp_merges = p.merged;
        s.bp_forward = read ? query.forwards : 0;
        s.bp_conflict = (read || s.bp_port_stall) ? p.conflicts : 0;
        stats.bp_conflicts += s.bp_conflict != 0;
        stats.bp_candidates += __builtin_popcount(w.mask);
        stats.bp_elided += __builtin_popcount(w.mask ^ p.issue);
        stats.bp_merged += __builtin_popcount(p.merged);
        stats.bp_forwarded += __builtin_popcount(s.bp_forward);
        if (pending || p.issue) {
            for (unsigned t = 0; t < tables; ++t) {
                auto& a = storage[t];
                const unsigned bit = 1u << t;
                bool incoming = p.issue & bit;
                if (p.merged & bit) {
                    a.fifo[p.slot[t]] = w.cells[t];
                    incoming = false;
                }
                if ((a.used || incoming) && !(read && (p.conflicts & bit))) {
                    const Cell& head = a.used ? a.fifo[0] : w.cells[t];
                    if (banks) {
                        const unsigned b = bank(t, head.index);
                        assert(!read || bank(t, query.cells[t].index) != b);
                        s.bp_write_banks |= Word(b) << (4*t);
                    }
                    a.ram[head.index] = head.data;
                    s.bp_writes |= bit;
                    if (a.used) {
                        for (unsigned i = 1; i < a.used; ++i) a.fifo[i-1] = a.fifo[i];
                        --a.used;
                        --pending;
                    } else incoming = false;
                }
                if (incoming) {
                    assert(a.used < depth);
                    a.fifo[a.used++] = w.cells[t];
                    ++pending;
                }
                s.bp_depths |= Word(a.used) << (4*t);
            }
        }
        if (read && banks) {
            for (unsigned t = 0; t < tables; ++t)
                s.bp_read_banks |= Word(bank(t, query.cells[t].index)) << (4*t);
        }
        stats.bp_physical += __builtin_popcount(s.bp_writes);
        stats.bp_pending = pending;
        stats.bp_occupancy += pending;
    }
};
} // namespace rv
