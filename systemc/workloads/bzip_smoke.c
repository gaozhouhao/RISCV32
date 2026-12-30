// Upstream libbzip2 round trip, independent of SPEC source and data.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "bzlib.h"
#include "bench/region.h"

void bz_internal_error(int code) { _Exit(code ? code : 1); }

int main(int argc, char **argv) {
    FILE *in = argc == 2 ? fopen(argv[1], "rb") : NULL;
    if (!in) return 1;
    char *input = malloc(INPUT_SIZE), *result = malloc(INPUT_SIZE);
    unsigned size = INPUT_SIZE + INPUT_SIZE / 100 + 601, recovered = INPUT_SIZE;
    char *compressed = malloc(size);
    if (!input || !result || !compressed) return 2;
    if (fread(input, 1, INPUT_SIZE, in) != INPUT_SIZE || fclose(in)) return 3;
    REGION_BEGIN();
    if (BZ2_bzBuffToBuffCompress(compressed, &size, input, INPUT_SIZE, 1, 0, 30)) return 4;
    if (BZ2_bzBuffToBuffDecompress(result, &recovered, compressed, size, 0, 0)) return 5;
    REGION_END();
    if (recovered != INPUT_SIZE || memcmp(input, result, INPUT_SIZE)) return 6;
    FILE *out = fopen("result.bin", "wb");
    if (!out || fwrite(compressed, 1, size, out) != size || fclose(out)) return 7;
    printf("bzip2 %u -> %u -> %u\n", (unsigned)INPUT_SIZE, size, recovered);
    free(compressed);
    free(result);
    free(input);
    return 0;
}
