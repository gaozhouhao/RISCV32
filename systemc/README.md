# RV64I 与 RV32E 逐周期仿真

`arch-explore` 分支在同一套 [RTL](../npc/vsrc/ysyx_25120302.v) 和 [SystemC](core.cpp) 源码上提供两种编译配置。默认保留 `0b68e92` 的 RV32E 基线。选择 RV64I 时，Makefile 同时为 Verilator 和 C++ 定义 `NPC_RV64`。沿用顺序流水线、前递、停顿、32 项分支预测表和 4 行指令缓存，每行 16 B。

| 配置 | 通用寄存器 | 独立 SystemC | 直连 RTL 对照 | I-cache RTL 对照 |
|---|---|---|---|---|
| RV64I | 32 × 64 位 | `build/rv64sc` | `build/npc64/Vcpu` | `build/cache64/Vcpu` |
| RV32E | 16 × 32 位 | `build/rv32sc` | `build/npc/Vcpu` | `build/cache/Vcpu` |

独立程序用 C++17 和 SystemC 执行镜像，无需 RTL、NEMU 或执行轨迹。对照程序同时运行独立模型和 Verilator RTL，在首个不一致周期报告信号名、两边的值和 PC。原 RV32E 的问题与测量结果见 [CPU 审查](REVIEW.md)。

## 快速开始

在云机的 Bash 中运行以下命令。

```bash
source /workspace/.riscv32/env.sh
cd /workspace/RISCV32/systemc
make deps
make -j2 check64
build/rv64sc build/tests64/loop64.bin
build/npc64/Vcpu build/tests64/loop64.bin
build/cache64/Vcpu build/tests64/loop64.bin --latency 8 --split-store --trace build/loop64.csv
make -j2 regression64
```

- `make rv64` 构建表中三个 RV64I 程序。单独构建模型可以用 `make build/rv64sc`。
- `make check64` 交叉编译 6 组定向测试，覆盖高编号寄存器、W 类运算、64 位移位、载入扩展、异常返回、计数器进位、FENCE.I 和 C 语言栈上数组。每组运行独立模型、直连对照、缓存对照以及外部读延迟 8 拍且 AW/W 分拍接收的缓存对照。另用 [Python](tests/transactions64.py) 从 `build/tests64/wide64.csv` 检查双字读写的顺序、数据和提交次数。
- `make regression64` 先执行定向测试，再从 `riscv-arch-test-am/riscv-test-suite/rv64i_m/I/src` 枚举并编译当前 51 个源文件。需要检出该子模块，也可用 `ARCH_TEST_DIR` 指定其根目录。镜像放在 `build/arch64`，两种配置的逐项结果写入 `build/{npc64,cache64}/regression.log`。通过表示程序返回成功且两边逐拍一致。部分测试只写签名，未与独立参考签名比较。
- 交叉编译使用 `-march=rv64i_zicsr_zifencei -mabi=lp64 -mcmodel=medany`。可用 `bash tests/compile64.sh build/demo -O2 tests/start64.S tests/loop64.c` 编译自带的裸机 C 示例。启动代码将栈顶设为 `0x81000000`，以 `main` 的返回值结束。使用这些选项需要避免依赖 libc、乘除法运行库和未实现的 CSR 指令。

## RV64I 的边界

- PC、通用寄存器、整数数据通路和已有机器态 CSR 扩展到 64 位。普通移位使用 6 位移位量，W 类运算使用低 32 位并对结果做符号扩展，W 类移位只取 5 位移位量。取指仍为固定 32 位。CSR 指令支持 CSRRW 和 CSRRS，计数器通过 `mcycle` 读写 64 位。
- AXI 物理地址和数据都保持 32 位。自然对齐的 LD/SD 在同一个 LSU 槽内依次访问 A 和 A+4，先低字后高字，第二次响应完成后才提交。CSV 中 `second_word` 标记第二次访问。超出 32 位物理地址空间或数据未自然对齐时，RV64 核在发出请求前触发异常。测试 RAM 仍只有 16 MiB。
- RV64 配置单独处理 AW/W 分拍握手、AXI 传输宽度、直连 FENCE.I 排空和 mcycle 写入优先级。RV32E 的已知问题继续由原回归检查。
- 使用本目录的仿真入口运行 RV64，原 NPC 调试器与 NEMU 差分链路仍面向 RV32E。测试范围是裸机整数程序，不含 M、A、F、D、C、MMU 或 Linux 启动。

## RV32E 基线与构建依赖

```bash
make -j2 check
build/rv32sc build/npc/pipeline.bin --trace build/pipeline.csv
build/rv32sc build/cache/pipeline.bin --cache --latency 8
```

- `make deps` 为 Debian 13 amd64 在 `build/deps` 中安装经 SHA-256 校验的 SystemC 3.0.1。已有系统级 SystemC 开发库时可以跳过这一步。先单独执行此目标，以便下一次 make 检测本地路径。
- `make` 只构建独立模型。其他环境可通过 pkg-config 或 `SC_FLAGS` 指定与 C++17 ABI 匹配的头文件和库。
- `make check` 构建模型和两份 RTL，对照定向测试。需要 Python 3、Verilator（已测 5.032）和 RISC-V GCC/Binutils（已测 14.2/2.44，可设 `CROSS_COMPILE`）。验证器依赖 Verilator 的内部信号名，升级时须核对 `rtl.cpp`。
- `make regression` 额外对照现有的 RV32E 架构测试镜像。云机上如缺镜像，先在仓库根目录执行 `rv32 check`。测试脚本按 `riscv-arch-test-am/riscv-test-suite/rv32e_m/E/src` 枚举用例，测试集为空或缺少任一镜像均失败。详细日志位于 `build/{npc,cache}/regression.log`。
- 原 RV32E RTL 有已知缺陷。`make check` 区分正常结束、程序报错、超时、逐拍不符。负向测试需要符合指定退出码和 CSV 中的故障特征才会报告 `REPRODUCED`。修复 RTL 后需将相应测试改成正常通过的断言。

## 运行与探索

输入为链接到 `0x80000000` 的小端裸二进制，RAM 为 16 MiB，剩余空间清零。遇到提交的 EBREAK 停止，用 x10 判定返回值。请在手写程序末尾放置 NOP 供投机取指，RTL 内部会对取回全零指令报错。程序从第一个非复位上升沿开始计数，包含最后一条 EBREAK。SystemC 时钟周期 2 ns 只用于调度，不代表可综合频率。

| 参数 | 语义 |
|---|---|
| 默认 | 独立 NPC，取指直连共享读仲裁器 |
| `--cache` | 切换到带 I-cache 的取指路径，默认 4 行，每行 16 B，直接映射 |
| `--lines N` | 缓存行数，需开启缓存 |
| `--latency N` | 外部 RAM 从 AR 握手到第一拍 R 的周期数，默认 1，后续连续返回，需开启缓存 |
| `--bp N` | 条件分支预测表项数，默认 32，0 表示总预测顺序执行 |
| `--split-store` | 外部 RAM 先接收 AW，下一拍接收 W，RV32E 可复现写通道死锁，RV64 验证分拍完成 |
| `--max N` | 最大执行周期，默认 10000000 |
| `--trace FILE` | 将逐拍信号写入 CSV，会覆盖同名文件 |

```bash
img=../riscv-arch-test-am/build/add-01-riscv32e-npc.bin
build/npc/Vcpu "$img"                     # 对照独立 NPC
build/cache/Vcpu "$img" --latency 8       # 对照带缓存的 CPU 顶层
for lines in 4 8 16; do
    build/rv32sc "$img" --cache --latency 8 --lines "$lines"
done
```

预测器和缓存的非默认容量只在独立模型中提供，验证程序会拒绝与 RTL 参数不符的运行。输出中 `raw` 和 `decode_wait` 分别统计 RAW 停顿和 ID 有效但 EX 未就绪的周期，两者可重叠。`mispred` 只统计条件分支，`redirects` 还含跳转和异常。`hits/misses` 统计被缓存接收的请求，包含被丢弃的错误路径。返回码 0 表示正常结束，1 为非零 x10，2 为超时，3 为逐拍差异，4 为参数或运行异常。

## 对照边界

- [core.hpp](core.hpp) 和 [core.cpp](core.cpp) 实现由上升沿触发的 SystemC 模块。IF/ID、ID/EX、EX/LS、LS/WB 四个槽位从本拍状态计算下一拍。执行时选择前递或等待，写回处理 CSR 与异常。读仲裁先寄存授权，LSU 优先。取指重定向后仍排空已发出的请求。缓存按四拍填充，读首拍延迟可调。
- [rtl.cpp](rtl.cpp) 使用单独的 RAM 和 RTL 引脚驱动的响应器。两个实例只共享初始镜像内容与测试参数。两者均先经历 31 个复位上升沿。CSV 每行对应一个非复位上升沿，流水线和总线信号在沿前采样，GPR 和 CSR 在沿后比较。空槽 PC、未写回的数据等无效字段归零。GPR 全量参与比较，CSV 仅记录写回增量。数字为十进制。
- `f/d/x` 表示前三个流水线边界，`commit` 表示写回提交。`ar/r/aw/w/b` 表示对应通道完成握手。`grant/owner` 的 0、1、2 分别表示空闲、数据、取指。状态编号见 [core.hpp](core.hpp)。支持串口写及 CLINT 计时器读，NPC 和缓存配置的计时器基址分别为 `0xa0000000`、`0x02000000`。
- 缓存验证取 `ARCH_YSYXSOC` 下的 CPU 顶层并覆盖复位地址，以便共用同一镜像。外部以确定性 RAM 代替 Flash、SDRAM 控制器和其他 SoC 设备。RAM 按整字读和 WSTRB 写，会容忍 RV32E 的 AXI 尺寸问题。没有验证任意 AXI 背压、总线错误、外部中断、完整 SoC 启动、越界寄存器或所有非法编码。逐拍一致仅覆盖已测程序、配置与观测信号，不能证明 ISA 合规性。
