#include "muldiv_timing.hpp"
#include <iostream>

int main() {
    using namespace rv::muldiv;
    static_assert(multiply.latency == 3 && multiply.initiation_interval == 1);
    static_assert(divide(UINT64_MAX, 2, false, false).latency == 26);
    std::uint64_t a, b;
    bool word, sign;
    unsigned r4, r8, count = 0;
    while (std::cin >> a >> b >> word >> sign >> r4 >> r8) {
        for (auto unit : {Divider::radix4, Divider::radix8}) {
            const auto expected = unit == Divider::radix4 ? r4 : r8;
            const auto timing = divide(a, b, word, sign, unit);
            if (timing.latency != expected || timing.initiation_interval != expected) {
                std::cerr << "timing mismatch at row " << count << '\n';
                return 1;
            }
        }
        ++count;
    }
    if (!count || !std::cin.eof()) return 1;
    std::cout << "PASS C++ timing for both radices, " << count << " input pairs\n";
}
