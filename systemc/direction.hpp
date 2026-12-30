#pragma once
#include "model.hpp"
#include <algorithm>

namespace rv {
// The BTB supplies targets separately. All tables are sampled at request
// acceptance. Only resolved conditional branches update direction state.
class DirectionTables {
    struct Entry {
        uint8_t tag{}, counter{}, useful{};
        bool valid{};
    };
    static constexpr unsigned lengths[] = {4, 8, 16, 32};
    Predictor kind;
    std::vector<uint8_t> base, global, chooser;
    std::array<std::vector<Entry>, 4> banks;
    unsigned width{};

    static uint32_t fold(uint32_t x, unsigned bits) {
        uint32_t result = 0;
        for (; x; x >>= bits) result ^= x;
        return result & ((1u << bits) - 1);
    }
    static void update(uint8_t& value, bool up, unsigned max = 3) {
        if (up && value < max) ++value;
        if (!up && value) --value;
    }
    struct Key { unsigned index; uint8_t tag; };
    Key key(unsigned bank, uint32_t pc, uint32_t history) const {
        const auto h = history & (UINT32_MAX >> (32 - lengths[bank]));
        const unsigned index = (pc ^ (pc >> width) ^ fold(h, width)) & (banks[bank].size() - 1);
        return {index, uint8_t((pc >> width) ^ (pc >> 2) ^ fold(h, 8) ^ (fold(h, 7) << 1))};
    }

public:
    struct Lookup {
        uint32_t history{}; // snapshot, never recompute from the current GHR
        uint16_t index{};   // global index or TAGE base index
        uint8_t provider{}; // 0 = base, 1..4 = tagged bank or 1 = global
        bool base{}, alternate{}, prediction{};
    };

    explicit DirectionTables(const Config& cfg) : kind(cfg.predictor) {
        const unsigned k = cfg.predictor_kib;
        if (kind == Predictor::Gshare) {
            global.resize(cfg.pht_entries);
        } else if (kind == Predictor::Tournament) {
            base.resize(1024*k);
            chooser.resize(1024*k);
            global.resize(2048*k);
        } else if (kind == Predictor::Tage) {
            // 512k two-bit base counters + 4 x 128k (valid, tag8, ctr3, u2).
            base.resize(512*k);
            for (auto& bank : banks) bank.resize(128*k);
        }
        auto size = kind == Predictor::Tage ? banks[0].size() : global.size();
        for (; size > 1; size >>= 1) ++width;
        reset();
    }
    void reset() {
        for (auto* table : {&base, &chooser, &global})
            std::fill(table->begin(), table->end(), 1);
        for (auto& bank : banks) std::fill(bank.begin(), bank.end(), Entry{});
    }

    Lookup lookup(Word address, uint32_t history) const {
        Lookup d;
        const uint32_t pc = address >> 2;
        if (!global.empty()) {
            d.index = (pc ^ fold(history, width)) & (global.size() - 1);
            d.prediction = global[d.index] >= 2;
        }
        if (base.empty()) return d;
        const unsigned b = pc & (base.size() - 1);
        d.base = base[b] >= 2;
        if (kind == Predictor::Tournament) {
            d.alternate = d.prediction; // save both candidates, independent of chooser
            d.provider = chooser[b] >= 2;
            if (!d.provider) d.prediction = d.base;
            return d;
        }
        d.history = history;
        d.index = b;
        d.prediction = d.base;
        // Parallel tag comparisons with longest-history priority.
        for (unsigned i = 0; i < banks.size(); ++i) {
            const auto k = key(i, pc, history);
            const auto& e = banks[i][k.index];
            if (e.valid && e.tag == k.tag) {
                d.provider = i + 1;
                d.alternate = d.prediction;
                d.prediction = e.counter >= 4;
            }
        }
        return d;
    }

    void train(Word address, const Lookup& d, bool taken) {
        if (!global.empty()) update(global[d.index], taken);
        if (base.empty()) return;
        const uint32_t pc = address >> 2;
        const unsigned b = pc & (base.size() - 1);
        update(base[b], taken);
        if (kind == Predictor::Tournament) {
            if (d.base != d.alternate) update(chooser[b], d.alternate == taken);
            return;
        }
        // An older instruction may have replaced our provider since lookup.
        if (d.provider) {
            const unsigned i = d.provider - 1;
            const auto k = key(i, pc, d.history);
            auto& e = banks[i][k.index];
            if (e.valid && e.tag == k.tag) {
                update(e.counter, taken, 7);
                if (d.prediction != d.alternate) update(e.useful, d.prediction == taken);
            }
        }
        if (d.prediction == taken) return;
        // Allocate at most one longer history. Age only the candidate set
        // on failed allocation, avoiding a whole-array sweep in one clock.
        std::array<Entry*, 4> candidates{};
        for (unsigned i = d.provider; i < banks.size(); ++i) {
            const auto k = key(i, pc, d.history);
            auto& e = banks[i][k.index];
            if (e.valid && e.tag == k.tag) return;
            if (!e.useful) {
                e = {k.tag, uint8_t(taken ? 4 : 3), 0, true};
                return;
            }
            candidates[i] = &e;
        }
        for (auto* e : candidates) if (e) --e->useful;
    }
};
} // namespace rv
