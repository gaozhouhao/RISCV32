#pragma once
#include "rob.hpp"

namespace rv {
// One head read and one architectural write per edge. No W.valid input.
// Select before collecting this cycle's execution/LSU completions.
struct CommitUnit {
    struct Action {
        unsigned id{};
        Op op = Op::Nop;
        Word cause{};
        bool csr_write{};
        bool redirect() const { return op == Op::Trap || op == Op::Mret; }
    };

    static Action select(const Rob& rob, Word tvec, Word epc, Sample& p) {
        const auto* e = rob.done_head();
        if (!e) return {};
        const unsigned id = rob.head();
        p.commit = 1;
        p.pc = e->pc;
        p.inst = e->inst;
        p.npc = e->op == Op::Trap ? tvec & ~Word(3) :
                e->op == Op::Mret ? epc : e->next;
        p.ebreak = e->op == Op::Trap && e->cause == 3;
        p.mmio = e->mmio;
        p.rd = e->rd;
        p.wen = e->rd != 0;
        if (p.wen) p.wdata = rob.read_result(id, 0);
        return {id, e->op, e->cause, e->csr_write};
    }
};

// A producer can leave EX long before reaching the head. Remember only
// the youngest outstanding writer of each register, never its value.
// Two source lookups, one retirement clear and one issue update per edge.
class PendingWrites {
    struct Writer {
        bool valid{};
        uint8_t id{};
        Op op = Op::Nop;
    };
    std::array<Writer, register_count> table{};
public:
    const auto& operator[](unsigned reg) const { return table.at(reg); }
    void retire(unsigned rd, unsigned id) {
        auto& w = table.at(rd);
        if (w.valid && w.id == id) w.valid = false;
    }
    void issue(unsigned rd, uint8_t id, Op op) {
        if (rd) table.at(rd) = {true, id, op};
    }
};
} // namespace rv
