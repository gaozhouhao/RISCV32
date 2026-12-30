// One doubleword per 64-byte line. A second sweep distinguishes a working
// set that fits from conflict evictions. RAM must extend past 0x82300000.
int main(void) {
    volatile unsigned long *p = (volatile unsigned long *)0x82000000UL;
    const unsigned lines = (3 << 20) / 64;
    for (unsigned i = 0; i < lines; ++i)
        p[8*i] = 0x1234000000000000UL + i;
    for (unsigned i = 0; i < lines; ++i)
        if (p[8*i] != 0x1234000000000000UL + i) return 1;
    return 0;
}
