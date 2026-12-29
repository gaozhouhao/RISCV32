// Freestanding LP64 test. Force real doubleword memory traffic on the stack.
_Static_assert(sizeof(unsigned long) == 8, "requires LP64");
int main(void) {
    volatile unsigned long data[32];
    const unsigned long seed = 0x89abcdef80000001UL;
    for (unsigned i = 0; i < 32; ++i)
        data[i] = seed + ((unsigned long)i << 32) + i;
    unsigned long sum = 0;
    for (unsigned i = 32; i != 0; --i)
        sum += data[i - 1];
    // Sum of 0..31 is 496. All operations wrap modulo 2^64.
    return sum != (seed << 5) + (496UL << 32) + 496UL;
}
