/*

#include <cstdio>
#include <cassert>
#include <cstdint>
#include <stdio.h>
#include <cstdlib>
#include <ctime>


#define REPLACE_FIFO   0
#define REPLACE_LRU    1
#define REPLACE_RANDOM 2

#define REPLACE_POLICY REPLACE_RANDOM

// #define OFFSET_WIDTH 2
// #define INDEX_WIDTH 4
// #define SET_WIDTH 2
#define WAY_WIDTH (INDEX_WIDTH - SET_WIDTH)

#define CACHE_LINE_BYTES (1 << OFFSET_WIDTH)
#define CACHE_NUM_LINES  (1 << INDEX_WIDTH)
#define CACHE_NUM_SETS   (1 << SET_WIDTH)
#define CACHE_NUM_WAYS   (1 << WAY_WIDTH)

#define TAG_WIDTH (32 - OFFSET_WIDTH - SET_WIDTH)


uint32_t valids[CACHE_NUM_SETS][CACHE_NUM_WAYS] = {0};
uint32_t tags[CACHE_NUM_SETS][CACHE_NUM_WAYS] = {0};


uint32_t find_set(uint32_t addr) {
    return (addr >> OFFSET_WIDTH) & ((1 << SET_WIDTH) - 1);
}


uint32_t find_tag(uint32_t addr) {
    return (addr >> (OFFSET_WIDTH + SET_WIDTH));
}

uint64_t cache_access_count = 0;
uint64_t cache_hit_count = 0;
uint64_t cache_miss_count = 0;


int main() {
    srand(1);
    static char *pc_trace_file = NULL;
    pc_trace_file = (char *)"./traces/pc_trace.txt";
    FILE *fp = fopen(pc_trace_file, "rb");
    assert(fp != NULL);

    uint32_t set;
    uint32_t index;
    uint32_t tag;
    uint32_t pc;
    while (fread(&pc, sizeof(pc), 1, fp) == 1) {
        cache_access_count ++;
        set = find_set(pc);
        tag = find_tag(pc);

        bool hit = false;
        for (int i = 0; i < CACHE_NUM_WAYS; i++) {
            if (valids[set][i] && tags[set][i] == tag) {
                hit = true;
                break;
            }
        }
        if (!hit) {
            for (int i = 0; i < CACHE_NUM_WAYS; i++) {
                if (valids[set][i] == 0) {
                    valids[set][i] = 1;
                    tags[set][i] = tag;
                    break;
                }
                else if (i == CACHE_NUM_WAYS - 1) {
                    int way = rand() % CACHE_NUM_WAYS;
                    valids[set][way] = 1;
                    tags[set][way] = tag;
                }
            }
        }

        if (hit) {
            cache_hit_count ++;
        }
        else {
            cache_miss_count ++;
        }
    }
    assert(cache_access_count == cache_hit_count + cache_miss_count);

    fclose(fp);

#ifdef BATCH_MODE
    char filename[256];
    sprintf(filename, "results/o%d_i%d_s%d.csv", OFFSET_WIDTH, INDEX_WIDTH, SET_WIDTH);
    fp = fopen(filename, "w");
    assert(fp != NULL);

    fprintf(fp, "%d\t|%d\t|%d\t|%lu\t\t|%lu\t\t|%lu\t\t|%.6f\n",
            OFFSET_WIDTH,
            INDEX_WIDTH,
            SET_WIDTH,
            cache_access_count,      // access
            cache_hit_count,        // hit
            cache_miss_count,       // miss
            (double)cache_hit_count / cache_access_count);  // hit rate
    fclose(fp);
#else
    printf("Cache access count: %lu\n", cache_access_count);
    printf("Cache hit count: %lu\n", cache_hit_count);
    printf("Cache miss count: %lu\n", cache_miss_count);
    printf("Cache hit rate: %.2f%%\n", (double)cache_hit_count / cache_access_count * 100.0);
#endif
    

    return 0;
}



*/


#include <cstdio>
#include <cassert>
#include <cstdint>
#include <cstdlib>

#define REPLACE_FIFO   0
#define REPLACE_LRU    1
#define REPLACE_RANDOM 2

#define REPLACE_POLICY REPLACE_RANDOM

// #define OFFSET_WIDTH 2
// #define INDEX_WIDTH 4
// #define SET_WIDTH 2

#define WAY_WIDTH (INDEX_WIDTH - SET_WIDTH)

#define CACHE_LINE_BYTES (1 << OFFSET_WIDTH)
#define CACHE_NUM_LINES  (1 << INDEX_WIDTH)
#define CACHE_NUM_SETS   (1 << SET_WIDTH)
#define CACHE_NUM_WAYS   (1 << WAY_WIDTH)

#define TAG_WIDTH (32 - OFFSET_WIDTH - SET_WIDTH)


class Cache {
private:
    uint32_t valids[CACHE_NUM_SETS][CACHE_NUM_WAYS];
    uint32_t tags[CACHE_NUM_SETS][CACHE_NUM_WAYS];

    uint64_t cache_access_count;
    uint64_t cache_hit_count;
    uint64_t cache_miss_count;

    uint32_t find_set(uint32_t addr) {
        return (addr >> OFFSET_WIDTH) & ((1 << SET_WIDTH) - 1);
    }

    uint32_t find_tag(uint32_t addr) {
        return addr >> (OFFSET_WIDTH + SET_WIDTH);
    }

public:
    Cache() {
        reset();
    }

    void reset() {
        cache_access_count = 0;
        cache_hit_count = 0;
        cache_miss_count = 0;

        for (int i = 0; i < CACHE_NUM_SETS; i++) {
            for (int j = 0; j < CACHE_NUM_WAYS; j++) {
                valids[i][j] = 0;
                tags[i][j] = 0;
            }
        }
    }

    bool access(uint32_t pc) {
        cache_access_count++;

        uint32_t set = find_set(pc);
        uint32_t tag = find_tag(pc);

        bool hit = false;

        for (int i = 0; i < CACHE_NUM_WAYS; i++) {
            if (valids[set][i] && tags[set][i] == tag) {
                hit = true;
                break;
            }
        }

        if (!hit) {
            for (int i = 0; i < CACHE_NUM_WAYS; i++) {
                if (valids[set][i] == 0) {
                    valids[set][i] = 1;
                    tags[set][i] = tag;
                    break;
                }
                else if (i == CACHE_NUM_WAYS - 1) {
                    int way = rand() % CACHE_NUM_WAYS;
                    valids[set][way] = 1;
                    tags[set][way] = tag;
                }
            }
        }

        if (hit) {
            cache_hit_count++;
        }
        else {
            cache_miss_count++;
        }

        return hit;
    }

    uint64_t get_access_count() const {
        return cache_access_count;
    }

    uint64_t get_hit_count() const {
        return cache_hit_count;
    }

    uint64_t get_miss_count() const {
        return cache_miss_count;
    }

    double get_hit_rate() const {
        if (cache_access_count == 0)
            return 0.0;

        return (double)cache_hit_count / cache_access_count;
    }
};


int main() {
    srand(1);

    Cache cache;

    const char* pc_trace_file = "./traces/pc_trace.txt";

    FILE* fp = fopen(pc_trace_file, "rb");
    assert(fp != NULL);

    uint32_t pc;

    while (fread(&pc, sizeof(pc), 1, fp) == 1) {
        cache.access(pc);
    }

    fclose(fp);

#ifdef BATCH_MODE

    char filename[256];

    sprintf(filename, "results/o%d_i%d_s%d.csv",
            OFFSET_WIDTH, INDEX_WIDTH, SET_WIDTH);

    fp = fopen(filename, "w");
    assert(fp != NULL);

    fprintf(fp, "%d\t|%d\t|%d\t|%llu\t\t|%llu\t\t|%llu\t\t|%.6f\n",
            OFFSET_WIDTH,
            INDEX_WIDTH,
            SET_WIDTH,
            (unsigned long long)cache.get_access_count(),
            (unsigned long long)cache.get_hit_count(),
            (unsigned long long)cache.get_miss_count(),
            cache.get_hit_rate());

    fclose(fp);

#else

    printf("Cache access count: %llu\n",
           (unsigned long long)cache.get_access_count());

    printf("Cache hit count: %llu\n",
           (unsigned long long)cache.get_hit_count());

    printf("Cache miss count: %llu\n",
           (unsigned long long)cache.get_miss_count());

    printf("Cache hit rate: %.2f%%\n",
           cache.get_hit_rate() * 100.0);

#endif

    return 0;
}