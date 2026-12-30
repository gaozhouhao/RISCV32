#pragma once
#include "model.hpp"
#include <algorithm>

namespace rv {
// Direct-mapped backward-branch trip counts. Speculation never writes the table.
class LoopPredictor {
    struct Entry {
        uint16_t tag{}, count{}, trip{}; // 16, 12, 12 bits respectively
        uint8_t confidence{};             // 2 bits
        bool valid{}, overflow{};
    };
    std::vector<Entry> table;
    unsigned shift = 2;
    unsigned index(Word pc) const { return (pc >> 2) & (table.size() - 1); }
    uint16_t tag(Word pc) const { return uint16_t(pc >> shift); }

public:
    explicit LoopPredictor(unsigned size) : table(size) {
        for (; size > 1; size >>= 1) ++shift;
    }
    void reset() { std::fill(table.begin(), table.end(), Entry{}); }

    // The caller suppresses the prediction if the count is stale because
    // another instance is still in flight, including this cycle's issue.
    bool predict(Word pc, bool& taken) const {
        const auto& e = table[index(pc)];
        if (!e.valid || e.tag != tag(pc) || e.overflow || e.confidence != 3) return false;
        taken = e.count != e.trip;
        return true;
    }

    void train(Word pc, bool taken) {
        auto& e = table[index(pc)];
        if (!e.valid || e.tag != tag(pc)) {
            if (!taken) return;
            e = {};
            e.tag = tag(pc);
            e.valid = true;
        }
        if (taken) {
            if (e.count == 4095) e.overflow = true;
            else ++e.count;
            if (e.count > e.trip) e.confidence = 0;
            return;
        }
        // Trip counts are the number of taken back edges before the exit.
        // Discard unrepresentable runs and short, noisy T/NT alternation.
        if (e.overflow || e.count < 2) {
            e.trip = e.confidence = 0;
        } else if (e.trip != e.count) {
            e.trip = e.count;
            e.confidence = 1;
        } else if (e.confidence < 3) ++e.confidence;
        e.count = 0;
        e.overflow = false;
    }
};
} // namespace rv
