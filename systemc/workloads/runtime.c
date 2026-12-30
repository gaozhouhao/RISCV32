// Single-process bare-metal adapter for Picolibc. The model zeroes BSS on load.
// File bytes are linked into guest RAM, so all input reads exercise the LSU.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

extern const unsigned char input_start[], input_end[];
extern int main(int, char **);

static const unsigned char *cursor;
static int input_get(FILE *file) {
    (void)file;
    return cursor == input_end ? _FDEV_EOF : *cursor++;
}

static int uart_put(char c, FILE *file) {
    (void)file;
    *(volatile unsigned char *)0x10000000 = c;
    return 0;
}

static FILE console = FDEV_SETUP_STREAM(uart_put, NULL, NULL, _FDEV_SETUP_WRITE);
static FILE source = FDEV_SETUP_STREAM(NULL, input_get, NULL, _FDEV_SETUP_READ);
FILE *const stdout = &console, *const stderr = &console, *const stdin = &source;

// Console output is ASCII. Each binary output byte is framed as ff 01 data.
static int file_put(char c, FILE *file) {
    (void)file;
    uart_put(0xff, NULL);
    uart_put(1, NULL);
    uart_put(c, NULL);
    return 0;
}
static FILE sink = FDEV_SETUP_STREAM(file_put, NULL, NULL, _FDEV_SETUP_WRITE);

FILE *fopen(const char *path, const char *mode) {
    if (!strcmp(path, "inp.in") && mode[0] == 'r') {
        cursor = input_start;
        clearerr(&source);
        return &source;
    }
    if ((!strcmp(path, "mcf.out") || !strcmp(path, "result.bin")) && mode[0] == 'w') return &sink;
    return NULL;
}

void _exit(int code) {
    register long status asm("a0") = code;
    asm volatile ("ebreak" :: "r"(status) : "memory");
    __builtin_unreachable();
}

int run_workload(void) {
    char name[] = "benchmark", input[] = "inp.in";
    char *argv[] = {name, input, NULL};
    cursor = input_start;
    return main(2, argv);
}
