// Exercise states unreachable with today's four-entry execution queue.
#include "shadow_rob.hpp"
#include <cassert>
#include <iostream>

using namespace rv;

template<class F> void reject(F invalid_event) {
    try {
        invalid_event();
    } catch (const std::logic_error&) {
        return;
    }
    throw std::runtime_error("invalid ROB event accepted");
}

int main() {
    ShadowRob rob;
    RobStats stats;
    Sample wb{};
    wb.commit = wb.wen = 1;
    wb.rd = 9;
    wb.inst = 0x100493;
    wb.pc = base;
    wb.npc = base + 4;
    wb.wdata = 1;
    auto push = [&] { return rob.allocate(base, wb.inst, Op::Imm, 9); };
    auto finish = [&](unsigned i) { rob.complete(i, Op::Imm, base, 1); };
    auto pop = [&](unsigned i) { rob.retire(i, Op::Imm, 0, 0, 0, wb); };

    // Identical PCs and instructions must still be distinguished by tag.
    for (unsigned i = 0; i < 16; ++i) {
        rob.begin(i+1);
        const auto id = push();
        assert(id == i);
        rob.issue(id, base, wb.inst, Op::Imm, wb.npc, 0);
        if (i) finish(id);
        rob.end(stats, i+1);
    }
    assert(rob.head() == rob.tail() && rob.valid() == 0xffff && stats.full == 1);
    rob.begin(17);
    reject(push);
    reject([&] { pop(0); }); // not complete
    reject([&] { pop(1); }); // younger, already complete
    reject([&] { finish(1); });
    finish(0);
    wb.wdata = 2;
    reject([&] { pop(0); });
    wb.wdata = 1;
    pop(0);
    const auto reused = push();
    assert(reused == 0 && !(rob.done() & 1));
    rob.end(stats, 16);
    rob.reset();
    assert(!rob.size() && !rob.valid() && !rob.done());
    reject([&] { finish(0); });
    std::cout << "PASS shadow ROB full, wrap, reuse, reset and rejected bad events\n";

    // Two writers, one port. Denied data stays unready, a branch can
    // complete in parallel and the subsequent W read must use stored data.
    stats = {};
    rob.begin(1, 1);
    const unsigned a = push();
    rob.issue(a, base, wb.inst, Op::Imm, wb.npc, 0);
    rob.end(stats, 1);
    rob.begin(2, 1);
    const unsigned b = push();
    rob.issue(b, base, wb.inst, Op::Imm, wb.npc, 0);
    rob.end(stats, 2);
    rob.begin(3, 1);
    const unsigned c = rob.allocate(base, 0x63, Op::Branch, 0);
    rob.issue(c, base, 0x63, Op::Branch, wb.npc, 0);
    const bool first = rob.complete(a, Op::Imm, base, 1);
    const bool second = rob.complete(b, Op::Imm, base, 2);
    const bool branch = rob.complete(c, Op::Branch, base, 0);
    assert(first && !second && branch && rob.done() == 5);
    reject([&] { finish(b); }); // duplicate request on one edge
    rob.end(stats, 3);
    rob.begin(4, 1);
    assert(rob.read_result(a, 0xdead) == 1);
    pop(a);
    reject([&] { rob.read_result(b, 2); });
    reject([&] { rob.end(stats, 2); }); // missing retry
    rob.complete(b, Op::Imm, base, 2);
    rob.end(stats, 2);
    rob.begin(5, 1);
    assert(rob.read_result(b, 0xdead) == 2);
    assert(stats.produced == 2 && stats.writes == 2 && stats.deferrals == 1);
    std::cout << "PASS bounded ROB writes, retry, status-only completion and data read\n";
}
