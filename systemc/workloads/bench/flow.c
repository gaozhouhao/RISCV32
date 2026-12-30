// Sparse unit-capacity assignment as a minimum-cost circulation.
#include <stdio.h>
#include <stdint.h>
#include "okalg.h"
#include "region.h"

enum { N = 72, DEGREE = 8, V = 2*N+2, E = N*(DEGREE+2)+1 };
static int src[E+1], dst[E+1], lo[E+1], cap[E+1], cost[E+1], x[E+1], pi[V+1];
static int arcs;
static void add(int a, int b, int min, int max, int c) {
    ++arcs;
    src[arcs]=a; dst[arcs]=b; lo[arcs]=min; cap[arcs]=max; cost[arcs]=c;
}
int main(void) {
    uint32_t seed = 314159;
    for (int i = 0; i < N; ++i) {
        add(V-1, i+1, 0, 1, 0);
        add(N+i+1, V, 0, 1, 0);
        for (int k = 0; k < DEGREE; ++k) {
            seed = seed * 1664525u + 1013904223u;
            int j = k ? (int)((seed >> 8) % N) : i;
            add(i+1, N+j+1, 0, 1, (int)(seed >> 18));
        }
    }
    add(V, V-1, N, N, 0);
    REGION_BEGIN();
    int status = okalg(V, E, src, dst, lo, cap, cost, x, pi);
    REGION_END();
    if (status) return 1;
    int conservation[V+1] = {0}, result = 0;
    for (int i = 1; i <= E; ++i) {
        if (x[i] < lo[i] || x[i] > cap[i]) return 2;
        conservation[src[i]] -= x[i];
        conservation[dst[i]] += x[i];
        result += x[i]*cost[i];
    }
    for (int i = 1; i <= V; ++i) if (conservation[i]) return 3;
    printf("minimum cost %d\n", result);
    return 0;
}
