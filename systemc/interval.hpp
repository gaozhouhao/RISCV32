#pragma once
#include "model.hpp"
#include <algorithm>
#include <iostream>
#include <stdexcept>

namespace rv {
inline void report_rob(std::ostream& out, const RobStats& last, const RobStats& first,
                       unsigned peak) {
    if (!last.allocated) return;
    out << " rob_start=" << first.live << " rob_live=" << last.live << " rob_peak=" << peak
        << " rob_allocated=" << last.allocated - first.allocated
        << " rob_completed=" << last.completed - first.completed
        << " rob_checked=" << last.checked - first.checked
        << " rob_squashed=" << last.squashed - first.squashed
        << " rob_occupancy=" << last.occupancy - first.occupancy
        << " rob_full=" << last.full - first.full
        << " rob_head_wait=" << last.head_wait - first.head_wait
        << " rob_younger_ready=" << last.younger_ready - first.younger_ready;
    if (last.head_commit)
        out << " rob_commit=1 rob_direct=" << last.direct - first.direct
            << " rob_detached_raw=" << last.detached_raw - first.detached_raw
            << " rob_full_stalls=" << last.full_stalls - first.full_stalls
            << " rob_ordered_stalls=" << last.ordered_stalls - first.ordered_stalls;
    if (last.ports) {
        out << " wb_ports=" << last.ports << " wb_start=" << first.pending
            << " wb_pending=" << last.pending << " wb_produced=" << last.produced - first.produced
            << " wb_writes=" << last.writes - first.writes
            << " wb_deferrals=" << last.deferrals - first.deferrals
            << " wb_conflicts=" << last.conflicts - first.conflicts
            << " wb_x_blocked=" << last.x_blocked - first.x_blocked;
        for (unsigned i = 0; i < last.arrivals.size(); ++i)
            out << " wb_new" << i << "=" << last.arrivals[i] - first.arrivals[i];
    }
}

// Passive monitor of a single interval between retired SLTI x0,x0,hint
// markers. Keep the simulator's global cycle counter and all timing intact.
class Interval {
    static constexpr Beat start = 0x6a102013, stop = 0x6a202013;
    bool active{}, complete{}, recovering{};
    Stats first{}, last{};
    unsigned rob_peak{};
    uint64_t issue{}, refill{}, redirect{}, front{};
    uint64_t queue_mem{}, queue_ex{}, load_raw{}, md_raw{}, div_busy{}, other{};
    uint64_t dc_lookup{}, dc_extra{}, lsu_other{}, branch_recovery{}, jump_recovery{};
    uint64_t retired_branches{}, commit_signature{};
    bool recovering_jump{};
public:
    void observe(const Sample& p, const Stats& s) {
        if (p.commit && p.inst == start) {
            if (active || complete) throw std::runtime_error("duplicate interval start");
            active = true;
            first = last = s;
            return;
        }
        if (p.commit && p.inst == stop) {
            if (!active) throw std::runtime_error("interval stop before start");
            complete = true;
            active = false;
            return;
        }
        if (!active) return;
        // EX can cross a retired marker by a different number of slots
        // under W and ROB retirement. Compare the stream at commit instead.
        if (p.commit) {
            retired_branches += (p.inst & 127) == 0x63;
            for (Word v : {p.pc, p.inst, p.npc, p.wen, p.rd, p.wdata})
                commit_signature = (commit_signature ^ v) * 1099511628211ULL;
        }
        // One issue slot per cycle. Prioritize an actual issue, then
        // an occupied decoder (full before RAW), then frontend starvation.
        if (p.d_valid) {
            recovering = false;
            if (p.d_ready) ++issue;
            else if (p.full_stall) {
                if (p.lsu_busy) ++queue_mem;
                else ++queue_ex;
            } else if (p.raw_load) ++load_raw;
            else if (p.raw_md) ++md_raw;
            else if (p.div_stall) ++div_busy;
            else ++other;
        } else if (p.ic_refill) ++refill;
        else if (recovering) {
            ++redirect;
            if (recovering_jump) ++jump_recovery;
            else ++branch_recovery;
        } else ++front;
        if (p.redirect && p.d_valid && p.d_ready) {
            recovering = true;
            recovering_jump = s.jumps != last.jumps;
        }
        // Independent retirement-side partition. Never add these counts
        // to the issue-side categories.
        if (p.lsu_busy && !(s.rob.head_commit && p.commit)) {
            if (p.commit) throw std::logic_error("retired while LSU blocked");
            if (s.dc_busy == last.dc_busy) ++lsu_other;
            else if (p.dc_lookup) ++dc_lookup;
            else ++dc_extra;
        }
        rob_peak = std::max(rob_peak, s.rob.live);
        last = s;
    }

    void report(std::ostream& out) const {
        if (!complete || last.cycles <= first.cycles)
            throw std::runtime_error("no complete, nonempty measurement interval");
        const auto cycles = last.cycles - first.cycles;
        if (issue + refill + redirect + front + queue_mem + queue_ex + load_raw +
            md_raw + div_busy + other != cycles || dc_lookup + dc_extra != last.dc_busy - first.dc_busy)
            throw std::logic_error("interval accounting mismatch");
        out << "ROI";
#define DELTA(x) out << " " #x "=" << (last.x - first.x)
        DELTA(cycles); DELTA(retired); DELTA(loads); DELTA(stores);
        DELTA(branches); DELTA(mispred); DELTA(jumps); DELTA(redirects);
        DELTA(btb_hits); DELTA(btb_hit_mispred); DELTA(jal); DELTA(returns);
        DELTA(loop_uses); DELTA(loop_exits); DELTA(loop_help); DELTA(loop_hurt);
        DELTA(bp_port_stalls); DELTA(bp_conflicts); DELTA(bp_candidates); DELTA(bp_elided);
        DELTA(bp_merged); DELTA(bp_forwarded); DELTA(bp_physical); DELTA(bp_occupancy);
        out << " bp_start_pending=" << first.bp_pending << " bp_pending=" << last.bp_pending;
        DELTA(direction_misses); DELTA(bp_overrides); DELTA(bp_bubbles);
        DELTA(jal_btb_hits); DELTA(jal_redirects);
        DELTA(hits); DELTA(misses); DELTA(dropped); DELTA(dc_hits); DELTA(dc_misses);
        DELTA(dc_refills); DELTA(dc_writebacks); DELTA(dc_busy); DELTA(mem_reads);
        DELTA(l1_active); DELTA(l2_hits); DELTA(l2_misses); DELTA(l2_writebacks);
        DELTA(l2_refills); DELTA(l2_wb_hits); DELTA(l2_wb_misses);
        DELTA(mem_writes); DELTA(mem_wait); DELTA(row_hits); DELTA(row_empty);
        DELTA(row_conflicts); DELTA(multiplies); DELTA(divides); DELTA(raw);
        DELTA(full_stalls); DELTA(div_stalls); DELTA(decode_wait);
#undef DELTA
#define VALUE(x) out << " " #x "=" << x
        VALUE(issue); VALUE(refill); VALUE(front); VALUE(branch_recovery);
        VALUE(jump_recovery); VALUE(queue_mem); VALUE(queue_ex); VALUE(load_raw);
        VALUE(md_raw); VALUE(div_busy); VALUE(other); VALUE(dc_lookup);
        VALUE(dc_extra); VALUE(lsu_other);
        VALUE(retired_branches); VALUE(commit_signature);
#undef VALUE
        report_rob(out, last.rob, first.rob, rob_peak);
        out << '\n';
    }
};
} // namespace rv
