#pragma once
// Retain the original include path for shadow-only users and incremental
// Verilator builds whose dependency files still reference this header.
#include "rob.hpp"

namespace rv {
using ShadowRob = Rob;
}
