"""Build portable guest programs from pinned upstream releases."""
import hashlib
from pathlib import Path
import subprocess

OUT = Path("build/int06")
BENCH = Path("workloads/bench")
SOURCES = {
    "glpk": ("g/glpk/glpk_5.0.orig.tar.gz", "glpk-5.0",
             "4a1013eebb50f728fc601bdd833b0b2870333c3b3e5a816eeba921d95bec6f15"),
    "sjeng": ("s/sjeng/sjeng_11.2.orig.tar.gz", "sjeng-11.2.orig",
              "b4538d225bdcacd788df4be00f585d279e51ae899974be23baff44f385b151de"),
    "x264": ("x/x264/x264_0.164.3108+git31e19f9.orig.tar.gz", "x264-0.164.3108+git31e19f9",
             "41606cb8e788a7f8c4514290646d4ba5c7bc68d9e1ccd1a73f446a90546913eb"),
    "lua": ("l/lua5.4/lua5.4_5.4.7.orig.tar.gz", "lua-5.4.7",
            "9fbf5e28ef86c69858f6d3d34eccc32e911c1a28b4120ff3e84aaa70cfbf1e30"),
}


def source(name):
    url, dirname, digest = SOURCES[name]
    path = OUT / Path(url).name
    if not path.exists():
        tmp = path.with_suffix(".part")
        subprocess.run(["curl", "-fsSL", "--retry", "2", "https://deb.debian.org/debian/pool/main/"+url,
                        "-o", tmp], check=True)
        tmp.replace(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"checksum mismatch for {path}")
    if not (OUT / dirname).is_dir():
        subprocess.run(["tar", "-xzf", path, "-C", OUT], check=True)
    return OUT / dirname


def build(name):
    out = OUT / name
    out.mkdir(parents=True, exist_ok=True)
    payload = b"0"
    if name == "bzip2":
        lib = Path("build/workloads/bzip2-1.0.8")
        payload = (lib / "sample1.ref").read_bytes()[:8192]
        args = ["-DBZ_NO_STDIO", f"-DINPUT_SIZE={len(payload)}", "-I", lib, "workloads/bzip_smoke.c"]
        modules = "bzlib blocksort huffman crctable randtable compress decompress"
    elif name == "glpk":
        lib = source(name) / "src/misc"
        (out / "env.h").write_text(
            "#include <limits.h>\n#include <stdlib.h>\n#include <assert.h>\n"
            "#define xassert assert\n#define xcalloc calloc\n#define xfree free\n")
        args = ["-fwrapv", "-I", out, "-I", lib, BENCH / "flow.c"]
        modules = "okalg"
    elif name == "sjeng":
        lib = source(name)
        (out / "config.h").write_text('#define VERSION "11.2"\n#define HAVE_STRSTR 1\n')
        args = ["-I", out, "-I", lib, "-fcommon", "-fwrapv", BENCH / "chess.c"]
        modules = "moves attacks search utils crazy ttable eval partner"
    elif name == "lua":
        lib = source(name) / "src"
        args = ["-I", lib, "-Dluai_makeseed(L)=314159u", BENCH / "script.c"]
        modules = ("lapi lcode lctype ldebug ldo ldump lfunc lgc llex lmem lobject lopcodes "
                   "lparser lstate lstring ltable ltm lundump lvm lzio lauxlib")
    elif name == "x264":
        lib = source(name)
        (out / "config.h").write_text(
            "#define HAVE_LOG2F 1\n#define HAVE_STRTOK_R 1\n#define HAVE_THREAD 0\n"
            "#define STACK_ALIGNMENT 16\n#define BIT_DEPTH 8\n#define HIGH_BIT_DEPTH 0\n")
        (out / "x264_config.h").write_text("#define X264_BIT_DEPTH 8\n#define X264_CHROMA_FORMAT 0\n")
        args = ["-I", out, "-I", lib, "-fno-strict-aliasing", BENCH / "video.c"]
        modules = ""
    else:
        raise ValueError(name)
    (out / "inp.in").write_bytes(payload)
    args += [lib / (file+".c") for file in modules.split()]
    if name != "bzip2":
        subprocess.run(["gcc", "-std=gnu11", "-O2", "-ffunction-sections", "-fdata-sections",
                        "-Wl,--gc-sections", *args, "-lm", "-o", out/"native"], check=True)
        result = subprocess.check_output([out/"native"], timeout=15)
        (out / "expected").write_bytes(result)
    subprocess.run(["bash", "workloads/build.sh", out, "64", "-DMEASURE_REGION", *args], check=True)
