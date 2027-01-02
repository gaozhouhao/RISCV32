#pragma once
#include "model.hpp"
#include <algorithm>
#include <stdexcept>
#include <string>

namespace rv {
// 16 physical slots. Retirement is selected either by W or by CommitUnit.
// Zero data ports selects the original unthrottled shadow observer.
class Rob {
public:
    static constexpr unsigned capacity = 16;
    struct Entry {
        Word pc{}, next{}, cause{};
        Beat inst{};
        Op op{};
        unsigned rd{}; // zero = no architectural integer write
        bool mmio{}, csr_write{};
    };
    struct Events {
        unsigned alloc{}, issue{}, complete{}, retire{}, squash{};
        unsigned request{}, grant{}, denied{};
        unsigned lsu_start{}, store_write{};
        bool x_blocked{};
        Beat alloc_inst{};
        unsigned alloc_rd{};
    };

private:
    std::array<Entry, capacity> entries{};
    // Allocation only touches metadata. Old data is invalid until Done.
    std::array<Word, capacity> values{};
    unsigned head_{}, tail_{}, count_{};
    unsigned valid_{}, issued_{}, done_{};
    unsigned ports{}, pending{};
    uint64_t cycle{};
    Events events{};

    static unsigned advance(unsigned i) { return (i + 1) % capacity; }
    void require(bool ok, const char* reason, unsigned id) const {
        if (!ok)
            throw std::logic_error("ROB cycle=" + std::to_string(cycle) +
                                   " slot=" + std::to_string(id) + " " + reason);
    }
    Entry& lookup(unsigned id) {
        require(id < capacity && (valid_ & (1u << id)), "invalid tag", id);
        return entries[id];
    }

public:
    void reset() { *this = {}; }
    void begin(uint64_t now, unsigned write_ports = 0) {
        cycle = now;
        ports = write_ports;
        events = {};
    }
    unsigned head() const { return head_; }
    unsigned tail() const { return tail_; }
    unsigned size() const { return count_; }
    unsigned valid() const { return valid_; }
    unsigned done() const { return done_; }
    const Events& edge() const { return events; }

    // Allocate once at the accepted F -> D transfer, after any removal
    // this cycle. Active retirement applies backpressure before this call.
    unsigned allocate(Word pc, Beat inst, Op op, unsigned rd) {
        const unsigned id = tail_, bit = 1u << id;
        require(!events.alloc && count_ < capacity && !(valid_ & bit), "overflow", id);
        entries[id] = {pc, 0, 0, inst, op, rd};
        events.alloc = bit;
        events.alloc_inst = inst;
        events.alloc_rd = rd;
        valid_ |= bit;
        tail_ = advance(tail_);
        ++count_;
        return id;
    }

    void issue(unsigned id, Word pc, Beat inst, Op op, Word next, Word cause,
               bool mmio = false, bool csr_write = false) {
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
        e.mmio = mmio;
        e.csr_write = csr_write;
        issued_ |= bit;
        events.issue = bit;
    }

    // Combinational priority chain, called in age order (oldest first).
    // A payload uses one 64-bit port. Independent status bits for x0,
    // branches, stores, etc. have no data-array access. On denial the EX
    // reservation keeps both tag and value stable and retries next cycle.
    bool complete(unsigned id, Op source, Word pc, Word value) {
        auto& e = lookup(id);
        const unsigned bit = 1u << id;
        require((issued_ & bit) && !((done_ | events.request) & bit) &&
                e.op == source && e.pc == pc, "wrong or repeated completion", id);
        if (e.rd) {
            events.request |= bit;
            if (ports && unsigned(__builtin_popcount(events.grant)) >= ports) {
                events.denied |= bit;
                return false;
            }
            events.grant |= bit;
            values[id] = value;
        }
        done_ |= bit;
        events.complete |= bit;
        return true;
    }

    bool ready(unsigned id) const { return done_ & (1u << id); }

    // Exclude current-edge completions even if queried after arbitration.
    const Entry* done_head() const {
        const unsigned bit = 1u << head_;
        return (valid_ & done_ & ~events.complete & bit) ? &entries[head_] : nullptr;
    }

    void dispatch_lsu(unsigned id) {
        events.lsu_start = 1u << id;
    }

    // Diagnostic only. Stores cannot pass an exception in this in-order
    // machine. At the actual L1 write edge, every older slot must already
    // be done or be the guaranteed hit returning from the data register.
    void check_store(unsigned id, unsigned returning) {
        const unsigned bit = 1u << id;
        const unsigned older = ((bit - 1) ^ ((1u << head_) - 1)) ^
                               (id < head_ ? (1u << capacity) - 1 : 0);
        require(!events.store_write && (issued_ & bit) && lookup(id).op == Op::Store &&
                !(older & ~(done_ | returning)), "unsafe L1 store", id);
        events.store_write = bit;
    }

    bool blocks_exit(unsigned id) {
        events.x_blocked = (events.denied & (1u << id)) != 0;
        return events.x_blocked;
    }

    // The legacy W path can sample a CSR on this same edge. Active
    // retirement always reads registered results, including CSR reads.
    Word read_result(unsigned id, Word bypass) const {
        require(id == head_ && ready(id) && entries[id].rd, "read before writeback", id);
        return (events.grant & (1u << id)) ? bypass : values[id];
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
        require(p.wen == (e.rd != 0) && e.rd == p.rd && (e.rd ? values[id] : 0) == p.wdata,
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

    // Completed instructions may now live only in the ROB. Every other
    // reservation still needs a distinct owner in D, EX or the LSU.
    void end_active(RobStats& r, unsigned owners, unsigned live) {
        require(!(owners & ~valid_) && unsigned(__builtin_popcount(owners)) == live,
                "invalid or duplicate pipeline owner", head_);
        require(!(valid_ & ~done_ & ~owners), "lost incomplete instruction", head_);
        end(r, live + __builtin_popcount(valid_ & ~owners));
    }

    void end(RobStats& r, unsigned pipeline_live) {
        if (ports) {
            require(!(pending & ~events.request) && !(events.denied & ~valid_) &&
                    !(events.denied & done_), "lost or prematurely completed write", head_);
            r.ports = ports;
            const unsigned arrivals = __builtin_popcount(events.request & ~pending);
            require(arrivals < r.arrivals.size(), "too many new result sources", head_);
            ++r.arrivals[arrivals];
            r.produced += arrivals;
            r.writes += __builtin_popcount(events.grant);
            r.deferrals += __builtin_popcount(events.denied);
            r.conflicts += events.denied != 0;
            r.x_blocked += events.x_blocked;
            pending = events.denied;
            r.pending = __builtin_popcount(pending);
        }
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
