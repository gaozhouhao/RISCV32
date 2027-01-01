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
}
