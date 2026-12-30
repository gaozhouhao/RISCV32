#pragma once
#include "tage_ports.hpp"
#include <algorithm>

namespace rv {
// The BTB supplies targets separately. All tables are sampled at request
// acceptance. Only resolved conditional branches update direction state.
class DirectionTables {
    static constexpr unsigned lengths[] = {4, 8, 16, 32};
    Predictor kind;
    std::vector<uint8_t> base, global, chooser;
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
        const unsigned index = (pc ^ (pc >> width) ^ fold(h, width)) & ((1u << width) - 1);
        return {index, uint8_t((pc >> width) ^ (pc >> 2) ^ fold(h, 8) ^ (fold(h, 7) << 1))};
    }

public:
    TagePorts ports;
    struct Lookup {
        TagePorts::Snapshot training;
        uint32_t history{}; // snapshot, never recompute from the current GHR
        uint16_t index{};   // global index or TAGE base index
        uint8_t provider{}; // 0 = base, 1..4 = tagged bank or 1 = global
        bool base{}, alternate{}, prediction{};
    };

    explicit DirectionTables(const Config& cfg) : kind(cfg.predictor), ports(cfg) {
        const unsigned k = cfg.predictor_kib;
        if (kind == Predictor::Gshare) {
            global.resize(cfg.pht_entries);
        } else if (kind == Predictor::Tournament) {
            base.resize(1024*k);
            chooser.resize(1024*k);
            global.resize(2048*k);
        }
        auto size = kind == Predictor::Tage ? 128*k : global.size();
        for (; size > 1; size >>= 1) ++width;
        reset();
    }
    void reset() {
        for (auto* table : {&base, &chooser, &global})
            std::fill(table->begin(), table->end(), 1);
        ports.reset();
    }

    Lookup lookup(Word address, uint32_t history) const {
        Lookup d;
        const uint32_t pc = address >> 2;
        if (!global.empty()) {
            d.index = (pc ^ fold(history, width)) & (global.size() - 1);
            d.prediction = global[d.index] >= 2;
        }
        if (kind == Predictor::Tournament) {
            const unsigned b = pc & (base.size() - 1);
            d.base = base[b] >= 2;
            d.alternate = d.prediction; // save both candidates, independent of chooser
            d.provider = chooser[b] >= 2;
            if (!d.provider) d.prediction = d.base;
            return d;
        }
        if (kind != Predictor::Tage) return d;
        d.history = history;
        d.index = pc & ((4u << width) - 1);
        d.base = ports.read(0, d.index, d.training).counter >= 2;
        d.prediction = d.base;
        // Parallel tag comparisons with longest-history priority.
        for (unsigned i = 0; i < 4; ++i) {
            const auto k = key(i, pc, history);
            const auto& e = ports.read(i+1, k.index, d.training);
            if (e.valid && e.tag == k.tag) {
                d.provider = i + 1;
                d.alternate = d.prediction;
                d.prediction = e.counter >= 4;
            }
        }
        return d;
    }

    void train_simple(Word address, const Lookup& d, bool taken) {
        if (!global.empty()) update(global[d.index], taken);
        if (base.empty()) return;
        const uint32_t pc = address >> 2;
        const unsigned b = pc & (base.size() - 1);
        update(base[b], taken);
        if (d.base != d.alternate) update(chooser[b], d.alternate == taken);
    }

    // All operands are from the fetch snapshot with intervening updates
    // bypassed. Provider selection and predictions stay as seen at fetch.
    TagePorts::Writes train_tage(Word address, const Lookup& d, bool taken) const {
        const auto& before = d.training;
        TagePorts::Writes w;
        auto b = before.cells[0].data;
        update(b.counter, taken);
        w.add(0, before, b);
        const uint32_t pc = address >> 2;
        if (d.provider) {
            const auto k = key(d.provider-1, pc, d.history);
            auto e = before.cells[d.provider].data;
            if (e.valid && e.tag == k.tag) {
                update(e.counter, taken, 7);
                if (d.prediction != d.alternate) update(e.useful, d.prediction == taken);
                w.add(d.provider, before, e);
            }
        }
        if (d.prediction == taken) return w;
        for (unsigned t = d.provider+1; t < TagePorts::tables; ++t) {
            const auto k = key(t-1, pc, d.history);
            const auto& e = before.cells[t].data;
            if (e.valid && e.tag == k.tag) return w;
            if (!e.useful) {
                w.add(t, before, {k.tag, uint8_t(taken ? 4 : 3), 0, true});
                return w;
            }
        }
        // No allocation possible. Age each of the longer-history candidates.
        for (unsigned t = d.provider+1; t < TagePorts::tables; ++t) {
            auto e = before.cells[t].data;
            --e.useful;
            w.add(t, before, e);
        }
        return w;
    }
};
} // namespace rv
