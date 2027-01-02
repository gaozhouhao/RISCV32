#pragma once
#include "model.hpp"
#include "direction.hpp"
#include "loop_predictor.hpp"
#include "memory_timing.hpp"
#include "dcache.hpp"
#include "commit.hpp"
#include <systemc>

namespace rv {
class Core : public sc_core::sc_module {
public:
    sc_core::sc_in<bool> clk{"clk"}, reset{"reset"};
    Sample sample;
    Stats stats;
    const Rob& reorder_buffer() const { return rob; }
    std::string uart;

#if SC_VERSION_MAJOR < 3
    SC_HAS_PROCESS(Core);
#endif
    Core(sc_core::sc_module_name name, Config cfg, const std::vector<Beat>& image);

private:
    struct Direction {
        DirectionTables::Lookup lookup;
        bool use_loop{}, loop_taken{};
        bool final_direction() const { return use_loop ? loop_taken : lookup.prediction; }
        bool conditional{}, taken{}; // BTB-recognized branch and its predicted direction
    };
    struct Slot {
        Direction direction;
        bool valid{}, write{}, csr_write{}, use1{}, use2{}, word_op{}, btb_hit{};
        Op op = Op::Nop;
        uint8_t rob_id{}; // reservation tag in either ROB mode
        Beat inst{};
        Word pc{}, pred{}, imm{}, cause{};
        Word result{}, next{}, addr{}, a{}, b{};
        uint64_t ready_at{}; // first bypass/transfer edge for a multi-cycle result
        unsigned rd() const { return (inst >> 7) & 31; }
        unsigned f3() const { return (inst >> 12) & 7; }
        unsigned rs1() const { return (inst >> 15) & 31; }
        unsigned rs2() const { return (inst >> 20) & 31; }
        bool control() const { return op == Op::Trap || op == Op::Mret; }
        bool memory() const { return op == Op::Load || op == Op::Store; }
    };
    enum Fetch { Idle, Send, Waiting };
    enum Fence { Open, Drain, Flush };
    enum Lsu { Free, LoadAddr, LoadData, StoreReq, StoreResp, Complete,
               DCProbe, DCWrite, DCResp, DCRead, DCFill, DCScan,
               L1Scan, L1Drain, L1Fill, L1Retry, L1Select, L1Return };
    enum Client { None, Data, Instr };
    enum Cache { Lookup, Response, RefillAddr = 3, RefillData };
    struct Bypass {
        bool valid{};
        uint8_t id{};
        Word data{};
    };
    struct State {
        // Pipeline registers at IF/ID, ID/EX, EX/LS and LS/WB.
        Slot f, d, w; // In ROB commit mode W holds only LSU/fence transactions.
        Word csr_data{}; // one serialized CSR write, applied only on retirement
        // Replaces the two non-memory bypass positions formerly in tag/data.
        std::array<Bypass, 2> bypass{};
        // Two ordered registers ahead of the existing single WB port.
        Slot tag, data;
        bool data_miss{}, l1_wb{};
        unsigned l1_set{}, l1_way{}, l1_beat{};
        // Reserve the destination at issue. Completed results can wait here
        // while an older operation owns LS/WB. The RTL baselines have one slot.
        std::array<Slot, rv64m ? 4 : 1> x{};
        Word fetch_pc = base, request = base, predicted{};
        bool predicted_hit{};
        Direction fetch_direction;
        bool override_pending{};
        Word override_pc{};
        uint32_t ghr{}, resolved_ghr{};
        Fetch fetch = Idle;
        bool stale{}, exception_pending{}, trap_pending{}, fence_pending{}, flush_done{};
        Fence fence = Open;
        Lsu lsu = Free;
        Client grant = None, owner = None;
        unsigned beat{};
        unsigned dc_set{}, dc_way{}, dc_ticks{}, dc_beat{};
        bool dc_retry{};
        uint64_t remaining{}, write_remaining{};
        MemoryPort port;
        bool aw_sent{}, w_sent{}, bvalid{}, second_word{};
        Beat store_data{}, store_mask{};
        Word bus_addr{};
        Beat read_data{};
        Cache cache = Lookup;
        Beat cache_data{};
    } s;
    struct Entry {
        bool valid{};
        Word pc{}, target{};
        unsigned count{};
        bool direct_jump{};
    };
    struct Line { bool valid{}; Word number{}; std::array<Beat, 4> data{}; };
    Config cfg;
    Rob rob;
    PendingWrites writers;
    Memory ram;
    DCache dc;
    L1Data l1;
    bool sram(Word addr) const { return addr - base < (Word(cfg.ram_mib) << 20); }
    std::vector<Entry> bp;
    DirectionTables directions;
    LoopPredictor loops;
    uint32_t history_mask{};
    std::vector<Line> lines;
    std::array<Word, register_count> regs{};
    Word status = 0x1800, tvec{}, epc{}, cause{};
    uint64_t counter{};

    static Slot decode(Word pc, Beat inst, Word pred);
    static Slot execute(Slot d, Word a, Word b, bool& taken);
    struct Prediction { Word next; bool hit; Direction direction; Word target{}; };
    void advance_history(State& next, bool branch, bool taken) const;
    Prediction predict(Word pc) const;
    void train(const Slot& x, bool taken);
    Word csr_read(Word addr) const;
    void commit(const CommitUnit::Action& action);
    uint64_t reserve_ram(State& next, Word addr, bool write, unsigned beats);
    void advance_bus(State& next, bool response_ready);
    void advance_dcache(State& next);
    static void access_word(Slot& op, DCache::Line& line);
    static void align_load(Slot& op);
    void advance_l1_pipe(State& next);
    void start_l2(State& next, bool writeback);
    void advance_l1_miss(State& next);
    void advance_store(State& next);
    void advance_fetch(State& next, bool response_ready);
    void advance_im_fetch(State& next, const Prediction& prediction, bool fence);
    void finish_rob(State& next, const Slot& issued, const CommitUnit::Action& action);
    void tick();
};
} // namespace rv
