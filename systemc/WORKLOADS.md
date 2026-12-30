# RV64IM 裸机工作负载

用 `make bench-int` 运行五个开源整数负载的 IPC 和瓶颈对照。详见 [逐周期测量与单变量实验](INTBENCH.md)。

## 快速运行

从仓库根目录进入 `systemc/`。当前云环境的新终端先用 `source /workspace/.riscv32/env.sh` 加载 SystemC 与已有工具路径。

```bash
cd systemc
make check-workloads
make check-dcache check-capacity
```

`make check-workloads` 自动编译模拟器、[文件读写测试](workloads/io_smoke.c)和[上游 bzip2 测试](workloads/bzip_smoke.c)。[依赖脚本](workloads/deps.sh)首次使用时从 Debian 下载固定版本的 GCC、binutils、Picolibc 和 bzip2 1.0.8，校验 SHA-256 并解压到 `build/workloads/`。适用于当前 Debian 13 x86-64 环境，需要 curl、dpkg-deb、tar、Python 3 以及约 2 GiB 磁盘。已解压后可离线重复运行。

| 工作负载默认参数 | 配置 |
|---|---|
| ISA 和 ABI | RV64IM / LP64，启动与异常入口使用 Zicsr |
| I-cache | 探索用的流水模式，2,048 行 × 16 B，共 32 KiB。`--ysyx-icache` 选择原版 64 B 和原版握手 |
| D-cache | 4 MiB，4 路，64 B 行，写回、写分配，单项阻塞，命中 8 拍 |
| 外存 | 单通道开页 DRAM，首拍基础延迟 40 拍，32 位总线 |
| RAM | bzip2 和文件测试为 64 MiB，429.mcf 尝试配置为 512 MiB |
| 周期上限 | 5,000,000,000，可用 `--max` 调整 |

上述默认值适用于 [run.py](workloads/run.py)。单独运行 `build/rv64imsc` 时保留原有默认配置。缓存访问时间和 DRAM 参数是探索假设，详见[周期模型](MEMORY.md)。

## 已验证的公开程序

压缩输入取上游 README 的前 4,096 字节。模拟器中的裸机程序执行压缩、解压并比较原文。主机再用 Python bz2 的相同压缩等级逐字节核对 2,047 字节的压缩结果。四组使用相同二进制，均提交 10,685,910 条指令，含启动、内存分配、输入、输出与结束。缓存从冷状态开始，结束时没有额外清空脏行。

| I-cache | D-cache | 总周期 | IPC | 相对同一前端关闭 D-cache |
|---|---|---:|---:|---:|
| 一生一芯 64 B | 关闭 | 208,613,666 | 0.0512 | 1.00× |
| 一生一芯 64 B | 4 MiB | 75,064,274 | 0.1424 | 2.78× |
| 流水 32 KiB | 关闭 | 142,084,234 | 0.0752 | 1.00× |
| 流水 32 KiB | 4 MiB | 34,488,616 | 0.3098 | 4.12× |

启用 D-cache 时均命中 2,741,745 次、缺失 17,831 次，命中率约 99.35%。这段短输入没有触发脏行替换。单独运行 `make check-capacity` 可检查大工作集的回写代价。两种 I-cache 同时改变了容量和握手，比较 D-cache 收益应固定 I-cache。此处使用公开库与自选输入，不具备 SPEC 计分条件。

```bash
python3 workloads/run.py bzip2 --ysyx-icache --dcache-mib 0
python3 workloads/run.py bzip2 --ysyx-icache
python3 workloads/run.py bzip2 --dcache-mib 0
python3 workloads/run.py bzip2
```

可加 `--input 路径` 替换 bzip2 输入。`--dcache-mib`、`--dc-latency` 和 `--ram-mib` 分别调整数据缓存容量、命中延迟和 RAM 容量。每种配置输出到 `build/workloads/程序-前端-d容量-t延迟/`，包含镜像、输入、控制台输出、结果文件和统计。相同配置重复运行会覆盖此前的文件。

## CPU2006 的 429.mcf 接入入口

目前缺少授权套件，尚未编译或运行正式 429.mcf。已用自写文件测试验证目录查找、构建、输入与两份输出的比较，并验证错误输出会被拒绝。拿到授权材料后，先尝试 `test` 输入。

```bash
SPEC2006_ROOT=/path/to/cpu2006 make mcf-test
```

脚本读取 `benchspec/CPU2006/429.mcf/src/*.c` 和 `data/test/input/inp.in`，使用 `SPEC_CPU`、`SPEC_CPU_LP64` 和 `SPEC_CPU_LINUX` 编译选项。标准输出与 `data/test/output/inp.out` 比较，文件输出与同目录的 `mcf.out` 比较。检查存在的参考文件，若两份都缺失则拒绝报告验证成功。当前只用逐字节比较，未接入官方 specdiff 或 runspec。源文件和工作目录可能需要根据实际版本适配。生成的镜像含输入数据，应保留在本地。

[启动入口](workloads/boot.S)在 `0x80000000` 启动，初始化栈、线程指针和异常入口。RAM 加载时清零 BSS。程序使用 Picolibc 的软浮点 RV64IM 库，堆与栈由[链接脚本](workloads/rv64.ld)划分，栈预留 1 MiB。`argv[1]` 为 `inp.in`，该文件随镜像装入内存，经 CPU 访存读取。输出经 UART 发回，正常返回值由 EBREAK 时的 a0 给出。异常处理器返回 128 加 mcause。

[裸机运行库](workloads/runtime.c)只提供单个顺序输入、一个输出文件和 ASCII 控制台，未提供 Linux、完整文件系统、动态链接或多线程支持。此路径用于单项功能验证与周期探索，尚不支持发布 SPEC CPU2006 分数。
