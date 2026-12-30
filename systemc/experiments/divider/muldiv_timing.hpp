#pragma once
#include <cstdint>

// Standalone execution-unit timing for use from the RV64 SystemC model.
// Count from the acceptance edge to the edge that registers a valid result.
namespace rv::muldiv {
struct Timing {
    unsigned latency;
    unsigned initiation_interval;
};

inline constexpr Timing multiply{3, 1};  // Pipelined Radix-8 Booth

enum class Divider { radix4, radix8 };

constexpr Timing divide(std::uint64_t dividend, std::uint64_t divisor,
                        bool word_op, bool signed_op, Divider unit = Divider::radix8) {
    const unsigned width = word_op ? 32 : 64;
    const std::uint64_t mask = word_op ? UINT32_MAX : UINT64_MAX;
    const auto magnitude = [=](std::uint64_t x) {
        x &= mask;
        // Unsigned negation also covers signed MIN and arbitrary W upper bits.
        return signed_op && (x >> (width - 1)) ? (-x & mask) : x;
    };
    const auto a = magnitude(dividend);
    const auto b = magnitude(divisor);
    if (b <= 1 || a < b) return {3, 3};

    const unsigned k = unit == Divider::radix8 ? 3 : 2;
    const auto top_digit = [k](std::uint64_t x) {
        unsigned index = 0;
        while ((x >>= k) != 0) ++index;
        return index;
    };
    const unsigned rounds = top_digit(a) - top_digit(b) + 1;
    return {4 + rounds, 4 + rounds};  // Single iterative unit for DIV and REM
}
} // namespace rv::muldiv
