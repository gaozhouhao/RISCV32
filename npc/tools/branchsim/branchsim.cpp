
#include <cstdio>
#include <cinttypes>
#include <cstdint>
#include <cstdlib>
#include <cstring>

#define REPLACE_FIFO   0
#define REPLACE_LRU    1
#define REPLACE_RANDOM 2

#define REPLACE_POLICY REPLACE_FIFO

// Keep direct builds with only the original three -D options working.
#ifndef PHT_INDEX_WIDTH
#define PHT_INDEX_WIDTH 7
#endif
#ifndef GHR_WIDTH
#define GHR_WIDTH 4
#endif
#ifndef LHT_INDEX_WIDTH
#define LHT_INDEX_WIDTH 5
#endif
#ifndef LHR_WIDTH
#define LHR_WIDTH 2
#endif

static_assert(OFFSET_WIDTH >= 0 && OFFSET_WIDTH < 32, "Invalid OFFSET_WIDTH");
static_assert(SET_WIDTH >= 0 && SET_WIDTH <= INDEX_WIDTH, "Invalid SET_WIDTH");
static_assert(INDEX_WIDTH >= 0 && INDEX_WIDTH < 31 && INDEX_WIDTH <= 32 - OFFSET_WIDTH,
              "Invalid INDEX_WIDTH");
static_assert(PHT_INDEX_WIDTH >= 0 && PHT_INDEX_WIDTH < 31 && PHT_INDEX_WIDTH <= 32 - OFFSET_WIDTH,
              "Invalid PHT_INDEX_WIDTH");
static_assert(LHT_INDEX_WIDTH >= 0 && LHT_INDEX_WIDTH < 31 && LHT_INDEX_WIDTH <= 32 - OFFSET_WIDTH,
              "Invalid LHT_INDEX_WIDTH");
static_assert(GHR_WIDTH >= 0 && GHR_WIDTH <= PHT_INDEX_WIDTH, "Invalid GHR_WIDTH");
static_assert(LHR_WIDTH >= 0 && LHR_WIDTH <= PHT_INDEX_WIDTH, "Invalid LHR_WIDTH");

#define WAY_WIDTH (INDEX_WIDTH - SET_WIDTH)

#define CACHE_NUM_LINES  (1 << INDEX_WIDTH)
#define CACHE_NUM_SETS   (1 << SET_WIDTH)
#define CACHE_NUM_WAYS   (1 << WAY_WIDTH)

#define TAG_WIDTH (32 - OFFSET_WIDTH - SET_WIDTH)

#define PHT_NUM_LINES (1 << PHT_INDEX_WIDTH)
#define LHT_NUM_LINES (1 << LHT_INDEX_WIDTH)
#define LHR_MASK ((1u << LHR_WIDTH) - 1)

enum {
    ALWAYS_NT, ALWAYS_T, BTFNT, ONE_BIT, TWO_BIT, TWO_BIT_SAME_PHT,
    GSHARE, GSELECT, LOCAL_HISTORY, PREDICTOR_COUNT
};


uint32_t valids[CACHE_NUM_SETS][CACHE_NUM_WAYS] = {0};
uint32_t tags[CACHE_NUM_SETS][CACHE_NUM_WAYS] = {0};
uint32_t targets[CACHE_NUM_SETS][CACHE_NUM_WAYS] = {0};
uint32_t fifo_ptr[CACHE_NUM_SETS] = {0};

uint32_t bht_1bit[CACHE_NUM_LINES] = {0};
uint32_t bht_2bit[CACHE_NUM_LINES] = {0};

uint8_t pht_2bit[PHT_NUM_LINES] = {0};
uint8_t pht_local[PHT_NUM_LINES] = {0};
uint32_t lht[LHT_NUM_LINES] = {0};

uint64_t branch_trace_count = 0;
uint64_t branch_hit_count[PREDICTOR_COUNT] = {0};
uint64_t btb_hit_count = 0;

// One valid bit, tag and full target per entry, plus one FIFO pointer per set.
const uint64_t btb_bits = 1ULL * CACHE_NUM_LINES * (1 + TAG_WIDTH + 32)
                        + 1ULL * CACHE_NUM_SETS * WAY_WIDTH;
const uint64_t pht_bits = 2ULL * PHT_NUM_LINES;
const uint64_t storage_bits[PREDICTOR_COUNT] = {
    0, 0, 0, CACHE_NUM_LINES, 2ULL * CACHE_NUM_LINES, pht_bits,
    pht_bits + GHR_WIDTH, pht_bits + GHR_WIDTH,
    pht_bits + 1ULL * LHT_NUM_LINES * LHR_WIDTH
};


typedef struct {
    uint32_t pc;
    uint32_t target;
    uint32_t taken;
} BranchTrace;


uint32_t find_set(uint32_t addr) {
    return (addr >> OFFSET_WIDTH) & (CACHE_NUM_SETS - 1);
}

uint32_t find_tag(uint32_t addr) {
    return (uint64_t)addr >> (OFFSET_WIDTH + SET_WIDTH);
}


bool btb_access(BranchTrace t) {
    uint32_t set = find_set(t.pc);
    uint32_t tag = find_tag(t.pc);

    for (int i = 0; i < CACHE_NUM_WAYS; i++) {
        if (valids[set][i] && tags[set][i] == tag) {
            return true;
        }
    }

    if (t.taken) {
        uint32_t way = fifo_ptr[set];

        valids[set][way] = 1;
        tags[set][way] = tag;
        targets[set][way] = t.target;

        fifo_ptr[set] = (fifo_ptr[set] + 1) % CACHE_NUM_WAYS;
    }

    return false;
}


bool always_nt(BranchTrace t) {
    return false;
}

bool always_t(BranchTrace t) {
    return true;
}

bool btfnt(BranchTrace t) {
    return t.target < t.pc;
}

void one_bit(BranchTrace t) {
    uint32_t index = (t.pc >> OFFSET_WIDTH) & (CACHE_NUM_LINES - 1);

    bool predict = bht_1bit[index];
    if (t.taken == predict) branch_hit_count[ONE_BIT]++;
    bht_1bit[index] = t.taken;
}

void two_bit(BranchTrace t) {
    uint32_t index = (t.pc >> OFFSET_WIDTH) & (CACHE_NUM_LINES - 1);

    bool predict = bht_2bit[index] >= 2;
    if (t.taken == predict) branch_hit_count[TWO_BIT]++;

    if (t.taken) {
        if (bht_2bit[index] < 3) bht_2bit[index]++;
    }
    else {
        if (bht_2bit[index] > 0) bht_2bit[index]--;
    }
}

void pht_access(uint64_t &hits, uint8_t &counter, uint32_t taken) {
    bool predict = counter >= 2;
    if (taken == predict) hits++;

    if (taken) {
        if (counter < 3) counter++;
    }
    else {
        if (counter > 0) counter--;
    }
}

void two_bit_same_pht(BranchTrace t) {
    uint32_t index = (t.pc >> OFFSET_WIDTH) & (PHT_NUM_LINES - 1);
    pht_access(branch_hit_count[TWO_BIT_SAME_PHT], pht_2bit[index], t.taken);
}

template<int entries, int history>
struct GlobalPair {
    uint8_t pht_gselect[entries] = {0};
    uint8_t pht_gshare[entries] = {0};
    uint32_t ghr_gselect = 0;
    uint32_t ghr_gshare = 0;
    uint64_t gselect_hits = 0;
    uint64_t gshare_hits = 0;

    void access(BranchTrace t) {
        uint32_t pc = t.pc >> OFFSET_WIDTH;
        uint32_t select_index = ((pc << history) | ghr_gselect) & (entries - 1);
        uint32_t share_index = (pc ^ ghr_gshare) & (entries - 1);
        pht_access(gselect_hits, pht_gselect[select_index], t.taken);
        pht_access(gshare_hits, pht_gshare[share_index], t.taken);
        ghr_gselect = ((ghr_gselect << 1) | t.taken) & ((1u << history) - 1);
        ghr_gshare = ((ghr_gshare << 1) | t.taken) & ((1u << history) - 1);
    }
};

void local_history(BranchTrace t) {
    uint32_t pc = t.pc >> OFFSET_WIDTH;
    uint32_t &lhr = lht[pc & (LHT_NUM_LINES - 1)];
    uint32_t index = ((pc << LHR_WIDTH) | lhr) & (PHT_NUM_LINES - 1);
    pht_access(branch_hit_count[LOCAL_HISTORY], pht_local[index], t.taken);
    lhr = ((lhr << 1) | t.taken) & LHR_MASK;
}

double hit_rate(uint64_t hits) {
    return branch_trace_count ? (double)hits / branch_trace_count : 0.0;
}

struct TageLite {
    enum {
        BASE_ENTRIES = 256, TABLES = 4, ENTRIES = 32,
        BITS = BASE_ENTRIES * 2 + TABLES * ENTRIES * (1 + 8 + 2 + 1) + 32
    };
    struct Entry {
        bool valid;
        uint8_t tag;
        uint8_t counter;
        bool useful;
    };

    uint8_t base[BASE_ENTRIES] = {};
    Entry table[TABLES][ENTRIES] = {};
    uint32_t ghr = 0;
    uint64_t hits = 0;

    static uint32_t fold(uint32_t value, int width) {
        uint32_t result = 0;
        while (value) {
            result ^= value;
            value >>= width;
        }
        return result & ((1u << width) - 1);
    }

    void access(BranchTrace t) {
        const int lengths[TABLES] = {4, 8, 16, 32};
        uint32_t pc = t.pc >> OFFSET_WIDTH;
        uint8_t *counter = &base[pc & (BASE_ENTRIES - 1)];
        Entry *candidate[TABLES];
        uint8_t tag[TABLES];
        int provider = -1;
        bool alternate = false;

        // Walk from shortest to longest, retaining the previous match as alternate.
        for (int i = 0; i < TABLES; i++) {
            uint32_t h = ghr & (UINT32_MAX >> (32 - lengths[i]));
            uint32_t index = (pc ^ (pc >> 5) ^ fold(h, 5)) & (ENTRIES - 1);
            tag[i] = ((pc >> 5) ^ (pc >> 13) ^ fold(h, 8) ^ (fold(h, 7) << 1)) & 0xff;
            candidate[i] = &table[i][index];
            if (candidate[i]->valid && candidate[i]->tag == tag[i]) {
                alternate = *counter >= 2;
                counter = &candidate[i]->counter;
                provider = i;
            }
        }

        bool predict = *counter >= 2;
        pht_access(hits, *counter, t.taken);
        if (provider >= 0 && predict != alternate) {
            candidate[provider]->useful = (predict == t.taken);
        }

        if (predict != t.taken) {
            // Allocate one longer history, preferring empty entries over replacements.
            int alloc = -1;
            for (int i = provider + 1; i < TABLES; i++) {
                if (!candidate[i]->valid) {
                    alloc = i;
                    break;
                }
                if (alloc < 0 && !candidate[i]->useful) alloc = i;
            }
            if (alloc >= 0) {
                Entry &entry = *candidate[alloc];
                entry.valid = true;
                entry.tag = tag[alloc];
                entry.counter = t.taken ? 2 : 1;
                entry.useful = false;
            }
            else {
                for (int i = provider + 1; i < TABLES; i++) candidate[i]->useful = false;
            }
        }
        ghr = (ghr << 1) | t.taken;
    }
};

const char advanced_line[] = "----------------------------------------------------------------------";
const int counter_width = 2;

template<int entries, int history>
void print_global_pair(const GlobalPair<entries, history> &pair) {
    static_assert(entries > 0 && (entries & (entries - 1)) == 0, "Invalid PHT size");
    static_assert(history >= 0 && (1u << history) <= entries, "Invalid GHR width");
    int index_width = 0;
    for (int n = entries; n > 1; n >>= 1) index_width++;

    printf("%4d%8d%6d%10d%10d%9.4f%%%9.4f%%%8d\n",
           entries, index_width, history, index_width - history, index_width,
           100.0 * hit_rate(pair.gselect_hits), 100.0 * hit_rate(pair.gshare_hits),
           entries * counter_width + history);
}

int run_advanced(FILE *fp) {
    GlobalPair<16, 3> pair16;
    GlobalPair<32, 4> pair32;
    GlobalPair<64, 4> pair64;
    GlobalPair<128, 4> pair128_h4;
    GlobalPair<128, 5> pair128_h5;
    GlobalPair<128, 6> pair128_h6;
    GlobalPair<128, 7> pair128_h7;
    GlobalPair<256, 6> pair256;
    GlobalPair<512, 8> pair512;
    GlobalPair<1024, 8> pair1024;

    BranchTrace trace;
    size_t bytes;
    while ((bytes = fread(&trace, 1, sizeof(trace), fp)) == sizeof(trace)) {
        if (trace.taken > 1) {
            fprintf(stderr, "Invalid branch outcome at record %" PRIu64 "\n", branch_trace_count + 1);
            return 1;
        }
        branch_trace_count++;
        pair16.access(trace);
        pair32.access(trace);
        pair64.access(trace);
        pair128_h4.access(trace);
        pair128_h5.access(trace);
        pair128_h6.access(trace);
        pair128_h7.access(trace);
        pair256.access(trace);
        pair512.access(trace);
        pair1024.access(trace);
    }
    if (ferror(fp) || bytes != 0) {
        fprintf(stderr, "Cannot read a complete branch trace record\n");
        return 1;
    }

    puts("================== BRANCH PREDICTOR COMPARISON ==================\n");
    printf("Total Branches : %" PRIu64 "\n", branch_trace_count);
    printf("BTB Entries    : %d\n", CACHE_NUM_LINES);
    printf("Counter Width  : %d bits\n\n", counter_width);
    puts(advanced_line);
    printf("%4s%8s%6s%10s%10s%10s%10s%8s\n",
           "PHT", "Index", "GHR", "PC(Sel)", "PC(Shr)", "Gselect", "Gshare", "Bits");
    puts(advanced_line);
    print_global_pair(pair16);
    print_global_pair(pair32);
    print_global_pair(pair64);
    puts(advanced_line);
    print_global_pair(pair128_h4);
    print_global_pair(pair128_h5);
    print_global_pair(pair128_h6);
    print_global_pair(pair128_h7);
    puts(advanced_line);
    print_global_pair(pair256);
    print_global_pair(pair512);
    print_global_pair(pair1024);
    puts(advanced_line);
    return 0;
}


int main(int argc, char **argv) {
    srand(1);
    const char *pc_trace_file = getenv("TRACE_FILE");
    if (!pc_trace_file) pc_trace_file = "./traces/branch_trace.txt";
    FILE *fp = fopen(pc_trace_file, "rb");
    if (!fp) {
        perror(pc_trace_file);
        return 1;
    }

    if (argc == 2 && strcmp(argv[1], "--advanced") == 0) {
        int status = run_advanced(fp);
        fclose(fp);
        return status;
    }

    static GlobalPair<PHT_NUM_LINES, GHR_WIDTH> global;
    BranchTrace trace;
    while (fread(&trace, sizeof(trace), 1, fp) == 1) {
        branch_trace_count++;

        if (btb_access(trace)) {
            btb_hit_count++;
        }

        if (trace.taken == always_nt(trace)) {
            branch_hit_count[ALWAYS_NT]++;
        }
        if (trace.taken == always_t(trace)) {
            branch_hit_count[ALWAYS_T]++;
        }
        if (trace.taken == btfnt(trace)) {
            branch_hit_count[BTFNT]++;
        }
        one_bit(trace);
        two_bit(trace);
        two_bit_same_pht(trace);
        global.access(trace);
        local_history(trace);
    }

    fclose(fp);
    branch_hit_count[GSELECT] = global.gselect_hits;
    branch_hit_count[GSHARE] = global.gshare_hits;

#ifdef BATCH_MODE
    char filename[256];
    if (PHT_INDEX_WIDTH == 7 && GHR_WIDTH == 4 && LHT_INDEX_WIDTH == 5 && LHR_WIDTH == 2) {
        snprintf(filename, sizeof(filename), "results/o%d_i%d_s%d.csv",
                 OFFSET_WIDTH, INDEX_WIDTH, SET_WIDTH);
    }
    else {
        snprintf(filename, sizeof(filename), "results/o%d_i%d_s%d_p%d_g%d_l%d_h%d.csv",
                 OFFSET_WIDTH, INDEX_WIDTH, SET_WIDTH,
                 PHT_INDEX_WIDTH, GHR_WIDTH, LHT_INDEX_WIDTH, LHR_WIDTH);
    }
    fp = fopen(filename, "w");
    if (!fp) {
        perror(filename);
        return 1;
    }

    // Keep the original ten columns first, including the five original hit rates.
    fprintf(fp, "%d,%d,%d,%" PRIu64 ",%.6f", OFFSET_WIDTH, INDEX_WIDTH, SET_WIDTH,
            branch_trace_count, hit_rate(btb_hit_count));
    for (int i = 0; i < PREDICTOR_COUNT; i++) {
        fprintf(fp, ",%.6f", hit_rate(branch_hit_count[i]));
    }
    fprintf(fp, ",%d,%d,%d,%d,%" PRIu64, PHT_INDEX_WIDTH, GHR_WIDTH,
            LHT_INDEX_WIDTH, LHR_WIDTH, btb_bits);
    for (int i = 0; i < PREDICTOR_COUNT; i++) {
        fprintf(fp, ",%" PRIu64 ",%" PRIu64, branch_trace_count - branch_hit_count[i], storage_bits[i]);
    }
    fprintf(fp, "\n");
    if (fclose(fp) != 0) {
        perror(filename);
        return 1;
    }
#else
    const char *names[PREDICTOR_COUNT] = {
        "Always Not Taken",
        "Always Taken",
        "BTFNT",
        "One Bit",
        "Two Bit (Original)",
        "Two Bit (Same PHT)",
        "Gshare",
        "Gselect",
        "Local History"
    };

    printf("============================================================\n");
    printf("Branch Prediction Simulation\n");
    printf("============================================================\n");
    printf("Total Branches       : %" PRIu64 "\n", branch_trace_count);
    printf("BTB Entries          : %d\n", CACHE_NUM_LINES);
    printf("BTB Hits             : %" PRIu64 "\n", btb_hit_count);
    printf("BTB Hit Rate         : %.2f%%\n", 100.0 * hit_rate(btb_hit_count));
    printf("BTB Storage          : %" PRIu64 " bit\n", btb_bits);
    printf("PHT Entries          : %d\n", PHT_NUM_LINES);
    printf("GHR Width            : %d\n", GHR_WIDTH);
    printf("LHT Entries          : %d\n", LHT_NUM_LINES);
    printf("LHR Width            : %d\n\n", LHR_WIDTH);

    printf("------------------------------------------------------------\n");
    printf("%-20s %10s %13s %13s\n", "Predictor", "Accuracy", "Mispredict", "Storage (bit)");
    printf("------------------------------------------------------------\n");
    for (int i = 0; i < PREDICTOR_COUNT; i++) {
        printf("%-20s %9.2f%% %13" PRIu64 " %13" PRIu64 "\n",
               names[i], 100.0 * hit_rate(branch_hit_count[i]),
               branch_trace_count - branch_hit_count[i], storage_bits[i]);
    }
    printf("------------------------------------------------------------\n");
#endif
    return 0;
}
