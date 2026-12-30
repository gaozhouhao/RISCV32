// Parse and interpret a table-building and integer aggregation script.
#include <stdio.h>
#include "lua.h"
#include "lauxlib.h"
#include "region.h"

int main(void) {
    lua_State *vm = luaL_newstate();
    if (!vm) return 1;
    static const char script[] =
        "local t, sum = {}, 0\n"
        "for i = 1, 2400 do\n"
        "  local k = 'item' .. ((i * 313) % 191)\n"
        "  t[k] = (t[k] or 0) + i\n"
        "  sum = (sum + t[k] * (i % 17)) % 1000000007\n"
        "end\n"
        "return sum";
    REGION_BEGIN();
    int status = luaL_loadbuffer(vm, script, sizeof(script)-1, "table");
    if (!status) status = lua_pcall(vm, 0, 1, 0);
    REGION_END();
    if (status || !lua_isinteger(vm, -1)) return 2;
    printf("table sum %ld\n", (long)lua_tointeger(vm, -1));
    lua_close(vm);
    return 0;
}
