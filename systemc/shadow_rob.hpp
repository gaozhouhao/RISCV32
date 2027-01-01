#pragma once
#include "model.hpp"
#include <algorithm>
#include <stdexcept>
#include <string>

namespace rv {
// Passive RV64IM observer. The pipeline owns all ready/valid decisions,
// forwarding, exceptions, stores and architectural updates. Each bit in
// an event mask identifies a physical slot, not a PC or a register.
class ShadowRob {
public:
    static constexpr unsigned capacity = 16;
    struct Entry {
        Word pc{}, next{}, value{}, cause{};
        Beat inst{};
        Op op{};
        unsigned rd{}; // zero = no architectural integer write
    };
    struct Events {
        unsigned alloc{}, issue{}, complete{}, retire{}, squash{};
        Beat alloc_inst{};
        unsigned alloc_rd{};
    };

private:
    std::array<Entry, capacity> entries{};
    unsigned head_{}, tail_{}, count_{};
    unsigned valid_{}, issued_{}, done_{};
    uint64_t cycle{};
    Events events{};

    static unsigned advance(unsigned i) { return (i + 1) % capacity; }
    void require(bool ok, const char* reason, unsigned id) const {
        if (!ok)
            throw std::logic_error("shadow ROB cycle=" + std::to_string(cycle) +
                                   " slot=" + std::to_string(id) + " " + reason);
    }
    Entry& lookup(unsigned id) {
        require(id < capacity && (valid_ & (1u << id)), "invalid tag", id);
        return entries[id];
    }

public:
    void reset() { *this = {}; }
    void begin(uint64_t now) { cycle = now; events = {}; }
    unsigned head() const { return head_; }
    unsigned tail() const { return tail_; }
    unsigned size() const { return count_; }
    unsigned valid() const { return valid_; }
    unsigned done() const { return done_; }
    const Events& edge() const { return events; }

    // Allocate once at the accepted F -> D transfer, after any removal
    // this cycle. Overflow is a model error, never a reason to stall IF.
    unsigned allocate(Word pc, Beat inst, Op op, unsigned rd) {
        const unsigned id = tail_, bit = 1u << id;
        require(!events.alloc && count_ < capacity && !(valid_ & bit), "overflow", id);
        entries[id] = {pc, 0, 0, 0, inst, op, rd};
        events.alloc = bit;
        events.alloc_inst = inst;
        events.alloc_rd = rd;
        valid_ |= bit;
        tail_ = advance(tail_);
        ++count_;
        return id;
    }

    void issue(unsigned id, Word pc, Beat inst, Op op, Word next, Word cause) {
        auto& e = lookup(id);
        const unsigned bit = 1u << id;
        require(!events.issue && !(issued_ & bit) && e.pc == pc && e.inst == inst,
                "wrong or repeated issue", id);
        // An address fault can turn a decoded load/store into a trap in EX.
        if (op == Op::Trap && (e.op == Op::Load || e.op == Op::Store)) {
            e.op = op;
            e.rd = 0;
        }
        require(e.op == op, "operation changed", id);
        e.next = next;
        e.cause = cause;
        issued_ |= bit;
        events.issue = bit;
    }

    // Multiple independent completion taps may fire on the same edge.
    // This records availability, not a grant on a shared writeback bus.
    void complete(unsigned id, Op source, Word pc, Word value) {
        auto& e = lookup(id);
        const unsigned bit = 1u << id;
        require((issued_ & bit) && !(done_ & bit) && e.op == source && e.pc == pc,
                "wrong or repeated completion", id);
        e.value = e.rd ? value : 0;
        done_ |= bit;
        events.complete |= bit;
    }

    // Compare the real WB event with the oldest reservation. Trap/MRET
    // targets and CSR reads are sampled from the pre-commit CSR state.
    void retire(unsigned id, Op op, Word cause, Word trap_vector, Word epc, const Sample& p) {
        auto& e = lookup(id);
        const unsigned bit = 1u << id;
        require(!events.retire && id == head_ && (done_ & bit), "out of order or not done", id);
        const Word npc = e.op == Op::Trap ? trap_vector & ~Word(3) :
                         e.op == Op::Mret ? epc : e.next;
        require(p.commit && e.pc == p.pc && e.inst == p.inst && e.op == op &&
                e.cause == cause && npc == p.npc, "commit identity/control mismatch", id);
        require(p.wen == (e.rd != 0) && e.rd == p.rd && e.value == p.wdata,
                "integer writeback mismatch", id);
        events.retire = bit;
        valid_ &= ~bit;
        issued_ &= ~bit;
        done_ &= ~bit;
        head_ = advance(head_);
        --count_;
    }

    // Only a retiring trap/MRET can discard allocated younger work in
    // this in-order pipeline. A resolving branch kills pre-allocation work.
    void squash_younger() {
        require(events.retire && !issued_, "unexpected issued survivor on trap", head_);
        events.squash = valid_;
        tail_ = head_;
        count_ = valid_ = 0;
    }

    void end(RobStats& r, unsigned pipeline_live) const {
        require(count_ == pipeline_live && count_ == unsigned(__builtin_popcount(valid_)) &&
                tail_ == (head_ + count_) % capacity && !(done_ & ~issued_) &&
                !(issued_ & ~valid_), "pipeline/ROB occupancy mismatch", head_);
        r.allocated += !!events.alloc;
        r.completed += __builtin_popcount(events.complete);
        r.checked += !!events.retire;
        r.squashed += __builtin_popcount(events.squash);
        r.live = count_;
        r.peak = std::max(r.peak, count_);
        r.occupancy += count_;
        r.full += count_ == capacity;
        const bool waiting = count_ && !(done_ & (1u << head_));
        r.head_wait += waiting;
        r.younger_ready += waiting && done_;
    }
};
} // namespace rv
