// Exercise the file and heap interfaces used by integer C workloads.
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    FILE *in = argc == 2 ? fopen(argv[1], "r") : NULL;
    char buf[80];
    long n, total = 0;
    if (!in || !fgets(buf, sizeof buf, in) || sscanf(buf, "%ld", &n) != 1 || n != 4)
        return 1;
    long *v = calloc(n, sizeof *v);
    if (!v) return 2;
    for (long i = 0; i < n; ++i) {
        if (fscanf(in, "%ld", &v[i]) != 1) return 3;
        total += v[i] * (i + 1);
    }
    free(v);
    if (fclose(in)) return 4;
    FILE *out = fopen("mcf.out", "w");
    if (!out || fprintf(out, "%ld\n", total) < 0 || fclose(out)) return 5;
    printf("items %ld\n", n);
    return 0;
}
