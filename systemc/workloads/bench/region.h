#pragma once
#if defined(__riscv) && defined(MEASURE_REGION)
#define REGION_BEGIN() __asm__ volatile ("slti zero, zero, 0x6a1" ::: "memory")
#define REGION_END()   __asm__ volatile ("slti zero, zero, 0x6a2" ::: "memory")
#else
#define REGION_BEGIN() ((void)0)
#define REGION_END() ((void)0)
#endif
