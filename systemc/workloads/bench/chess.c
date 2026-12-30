// Reuse the upstream globals and discard its interactive entry point.
int init_segtb(void);
#define main interactive_main
#include "sjeng.c"
#undef main
#include "region.h"

unsigned long bookidx;
int book_ply;

int main(void) {
    Variant = Normal;
    memcpy(material, std_material, 14 * sizeof(int));
    initialize_zobrist();
    init_game();
    initialize_hash();
    raw_nodes = 0;
    REGION_BEGIN();
    perft(3);
    REGION_END();
    printf("perft %ld\n", raw_nodes);
    return raw_nodes != 8902;
}
