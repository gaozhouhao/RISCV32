# RV64IM、RV64I 与 RV32E 逐周期仿真

用 `make bench-int` 运行五个开源整数负载的 IPC 和瓶颈对照。详见 [逐周期测量与单变量实验](INTBENCH.md)。

`arch-explore` 分支在同一套 [RTL](../npc/vsrc/ysyx_25120302.v) 和 [SystemC](core.cpp) 源码上提供两种编译配置。默认保留 `0b68e92` 的 RV32E 基线。选择 RV64I 时，Makefile 同时为 Verilator 和 C++ 定义 `NPC_RV64`。沿用顺序流水线、前递、停顿、32 项分支预测表和 4 行指令缓存，每行 16 B。另提供仅用于 SystemC 的 RV64IM 探索配置。

| 配置 | 通用寄存器 | 独立 SystemC | 直连 RTL 对照 | I-cache RTL 对照 |
|---|---|---|---|---|
| RV64IM | 32 × 64 位 | `build/rv64imsc` | — | — |
| RV64I | 32 × 64 位 | `build/rv64sc` | `build/npc64/Vcpu` | `build/cache64/Vcpu` |
| RV32E | 16 × 32 位 | `build/rv32sc` | `build/npc/Vcpu` | `build/cache/Vcpu` |

独立程序用 C++17 和 SystemC 执行镜像，无需 RTL、NEMU 或执行轨迹。对照程序同时运行独立模型和 Verilator RTL，在首个不一致周期报告信号名、两边的值和 PC。原 RV32E 的问题与测量结果见 [CPU 审查](REVIEW.md)。

## RV64IM 大容量数据缓存与裸机程序

`make check-dcache` 验证 4 MiB 写回缓存，`make check-capacity` 比较 1 MiB 和 4 MiB 缓存。`make check-workloads` 运行文件读写和上游 bzip2 压缩解压，首次使用会下载公开交叉工具链和源码到 `build/workloads/`。运行条件、测量方法和 CPU2006 `429.mcf` 的授权输入接口见 [工作负载说明](WORKLOADS.md)。

独立的 [L1 D-cache 时序与面积实验](experiments/l1d/README.md) 比较了 Nangate45 下 16、32、64 KiB 各 2、4、8 路的命中路径，验证了 32 KiB 八路的两拍流水。用 `--l1d` 启用[两级数据缓存与流水 LSU](L1D.md)，用 `make bench-l1d` 比较五个整数负载。原 `--dcache` 配置保留用于对照。

RV64IM 默认由条件分支与 JAL 共享 512 项直接映射 BTB，JALR 仍在执行时重定向。`make bench-jal` 比较 JAL 预测开关，`make bench-btb` 复现仅预测条件分支时的六组容量实验。用 `make check-jal check-btb` 验证冲突和预测行为。详见 [分支预测实验](BTB.md)。

RV64IM 可用 `--gshare --ghr 12 --pht 8192` 试验独立的方向表。`make check-gshare` 逐拍检查历史恢复与计数器，`make bench-gshare` 扫描历史长度和 PHT 容量。详见 [Gshare 实验](GSHARE.md)。

`make bench-predictors` 比较同容量 Gshare、Tournament 和简化 TAGE，覆盖一拍查询和两拍纠正。`make check-predictors` 独立重放预测与恢复。详见[多表预测实验](PREDICTORS.md)。

`make bench-loop` 测试循环预测和单端口训练，`make check-loop` 逐拍检查退出与恢复。参见[循环预测结果](LOOP.md)和 [Nangate45 反馈路径时序](experiments/tage/README.md)。

`make bench-banks` 比较 4 KiB 两拍 TAGE 的多 Bank 单端口 SRAM、训练写缓冲与冗余写消除。`make check-banks` 检查每拍端口、合并、转发和提交。参见[配置与 IPC 实测](BANKS.md)。

## RV64IM 影子 ROB

`--shadow-rob` 开启 16 项影子重排序缓冲区。`--check-shadow-rob` 额外运行一个关闭观察的实例做逐拍对照。`make rob-demo` 生成可逐拍查看的 `build/rob/rob.html`，`make bench-rob` 跑五个开源负载。详见[接口、队列结构和完成与提交的区别](ROB.md)。

## RV64IM 执行单元写回 ROB

`--rob-wb 2` 使用两个 64 位结果写端口。可选 1、2 或 3 个端口，与影子模式互斥。原 W 级仍控制顺序提交。`make check-rob-wb` 逐拍检查仲裁和重试，`make bench-rob-wb` 比较五个开源负载。详见[写回接口与 IPC 结果](ROB_WRITEBACK.md)。

## RV64IM 队头提交

`--rob-commit` 启用 16 项 ROB 的 [Commit Unit](COMMIT.md)，默认两个结果写口，每拍最多提交一条已完成的队头指令。用 `make check-commit` 验证逐拍行为，`make bench-commit` 对照原 W 级。

## RV64IM 执行单元

```bash
source /workspace/.riscv32/env.sh
cd /workspace/RISCV32/systemc
make rv64im
make check64im
build/rv64imsc build/im/pipeline.bin --trace build/im/direct.csv
make regression64im
```

构建依赖与下方 RV64I 相同，独立运行无需 Verilator。编译裸机程序时，可执行 `bash tests/compile64.sh build/demo-im -march=rv64im_zicsr_zifencei -O2 tests/start64.S tests/loop64.c`。RV64IM 模型按 1 ns 一个上升沿调度。延迟取自 [乘法器](experiments/booth/balance/README.md) 和 [除法器](experiments/divider/README.md) 的 Nangate45 独立综合实验，复用[时序函数](experiments/divider/muldiv_timing.hpp)。整核的队列、选择器和前递路径尚未综合。

| 指令 | 发射至可前递的间隔 | 最小发射间隔 |
|---|---:|---:|
| MUL、MULH、MULHSU、MULHU、MULW | 3 拍 | 1 拍 |
| DIV、DIVU、REM、REMU | 通常 5–26 拍 | 等于当前指令的延迟 |
| DIVW、DIVUW、REMW、REMUW | 通常 5–15 拍 | 等于当前指令的延迟 |

- 除数绝对值为 0 或 1、被除数绝对值小于除数时，除法与取余均为 3 拍。其余情况按两个幅值的最高非零八进制位序号差加 5 拍计算。除零、带符号溢出、余数符号和 W 结果符号扩展按 RV64M 处理。DIV 与 REM 共用一台迭代除法器，未做指令融合。
- EXU 保持顺序单发射。RV64IM 将 EX/LS 单槽扩成 4 项顺序队列，这是本次探索的容量假设。每条指令在发射时预留一项。模型在发射时用整数运算算出 M 结果，并在指定完成沿开放前递和出队。乘法和除法可同时完成，结果各自留在预留项中。按程序顺序，只有队首能进入 LS/WB。RV64IM 的 LS/WB 槽可以在提交时装入下一项，寄存器堆每拍最多写一个目的寄存器。
- 前递选最近的同名写寄存器，未就绪时停发。后续指令无法绕过停在发射口的指令。只有队列满且当拍无法出队时才因空间不足停发，已接受的乘除法继续计算。加载和 CSR 必须等到 WB 才可转发。分支重定向保留更老的结果，访存副作用和异常按序处理。正常取指也会限制吞吐，乘法器每拍可接收一条只描述执行单元能力。
- CSV 中 `d_valid && d_ready` 表示发射，`d_pc` 为其 PC。`mul_issue/div_issue` 和 `m_latency` 标记 M 指令及延迟，`mul_done_pc/div_done_pc` 只在结果首次可用时有效。`ex_count` 为沿前占用，`x_valid` 表示队首已就绪。`full_stall`、`div_stall`、`raw_stall` 分别记录空间不足、除法器忙和数据依赖，可重叠。`commit` 对应独立的提交事件。
- `make check64im` 运行[定向流水测试](tests/m_pipeline.S)，覆盖连续发射、同时完成、前递、写回背压、异常及错误路径。另用 Python 参考结果核对 3,510 条 M 指令的算术、完成拍和写回。`make regression64im` 再编译 `rv64i_m/M/src` 的 13 组架构测试，分别在直连、流水缓存加 8 拍读延迟、一生一芯缓存加 DRAM、流水缓存加 4 MiB D-cache 和 DRAM、流水缓存加两级数据缓存和 DRAM 五种配置下运行。其中第二、第三种配置启用分拍写。RV64IM 没有对应的 CPU RTL，原有两套锁步配置保持独立。

### RV64IM 取指与写回

默认取指直连共享读总线，外存为固定延迟。`--cache` 选择下文的流水 I-cache，`--ysyx-icache` 选择原版 [ICACHE.sv](../npc/vsrc/ICACHE.sv) 的握手。两者都可配 `--memory dram` 计入读写争用与行延迟。详见 [RV64IM 访存模型与 IPC 对照](MEMORY.md)。

以下描述 `build/rv64imsc` 的流水缓存配置及其共用的后端。

- 取指端有一个寄存响应槽和一个 IF/ID 槽。PC 只在请求被接收或发生重定向时更新。每拍最多读一个指令字，缓存命中时，旧响应可以送入 IF/ID，同时把下一次查询结果锁存在响应槽。下游堵塞时保留数据、PC 和预测值。预测表同拍查询、训练同一项时读取旧值。
- 缓存缺失独占端口，整行 16 B 分四拍回填，从回填数据中锁存目标字，最后一拍写入之后才交付。读总线仲裁按先数据后取指，授权先寄存，全局仅允许一笔未完成的读。直连模式依次经过请求、授权后发地址、收数据和交付响应，连续顺序取指的最短间隔为 4 拍。
- 分支重定向清空年轻指令，在途请求继续排空，过期响应丢弃。取指越界或未对齐按随指令传递的异常处理，错误路径可被清除。FENCE.I 在较老存储完成后提交，等待在途读取排空，再清除缓存和预测表有效位，从下一条指令恢复。
- LS/WB 用同一个时钟沿写出旧值并接收队首，不能同时提交两条。未开启 `--l1d` 时，阻塞式 LSU 在访存期间保有该槽，收到最后的 R 或 B 响应后，下一拍才允许提交和替换。关闭 D-cache 时 LD/SD 需两笔 32 位传输。开启后走 64 位数据端口。`--l1d` 在 LS/WB 前加入两级顺序流水，命中可每拍接受一笔，缺失时冻结后续请求。没有存储缓冲或乱序发射。
- 轨迹中 `if_accept` 对应 `fetch_pc` 的新请求，`if_hit/if_miss` 记录缓存查询。`if_response` 和 `if_pc` 描述沿前的响应槽，`if_drop` 表示该响应被丢弃。检查吞吐率时只统计有效且就绪的握手，不能反复统计被保持的有效槽。

`make check64im` 还运行[流水线握手检查](tests/check_flow.py)、[连续乘法与自修改代码测试](tests/flow64.S)和双字总线检查。在数据流水线为空且取指命中、没有停顿时，一条普通 ALU 指令在第 t 拍接收取指请求，t+1 拍响应，t+2 拍 IF/ID 交付，t+3 拍发射，t+4 拍进入 LS/WB，t+5 拍提交。不同指令在这些阶段重叠。每拍一条对应 `--cache` 的稳态吞吐量。`--ysyx-icache` 命中时最短两拍取一条。

| 同一镜像及参数 | 旧模型周期（6be4257） | 新模型周期 | 新模型 IPC |
|---|---:|---:|---:|
| throughput.S，缓存，外存 1 拍 | 2,101 | 551 | 0.940 |
| throughput.S，直连 | 2,595 | 2,085 | 0.248 |
| loop64.c，缓存，外存 1 拍 | 2,035 | 983 | 0.487 |
| loop64.c，缓存，外存 8 拍，分拍写 | 2,574 | 1,589 | 0.301 |

从复位释放计到 EBREAK 提交。上述镜像的 PC、指令、下一 PC、目的寄存器及写回数据按提交顺序比较一致。`throughput.S` 循环 64 次，去掉首尾两轮后，缓存模式的 496 条指令连续 496 拍提交。以上是特定裸机程序的周期统计。1 ns 是模型目标，端口、前递、反压与控制路径尚未做整核时序验证。

```bash
make check64im
build/rv64imsc build/im/throughput.bin --cache --trace build/im/warm.csv
bash tests/compile64.sh build/im/loop64 -O2 tests/start64.S tests/loop64.c
build/rv64imsc build/im/loop64.bin --cache --latency 8 --split-store
```

## RV64I 快速开始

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
- 使用本目录的仿真入口运行 RV64，原 NPC 调试器与 NEMU 差分链路仍面向 RV32E。RV64I 锁步配置只覆盖裸机整数程序，不含 M、A、F、D、C、MMU 或 Linux 启动。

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

输入为链接到 `0x80000000` 的小端裸二进制，默认 RAM 为 16 MiB，剩余空间清零。遇到提交的 EBREAK 停止，用 x10 判定返回值。请在手写程序末尾放置 NOP 供投机取指，RTL 内部会对取回全零指令报错。程序从第一个非复位上升沿开始计数，包含最后一条 EBREAK。RV32E 和 RV64I 的 SystemC 时钟周期 2 ns 只用于调度，不代表可综合频率。

| 参数 | 语义 |
|---|---|
| 默认 | 独立 NPC，取指直连共享读仲裁器 |
| `--cache` | 带 I-cache 的取指路径，默认 4 行，每行 16 B，直接映射。RV64IM 允许发送响应与接收下个请求重叠 |
| `--lines N` | 缓存行数，需开启缓存。`--ysyx-icache` 固定 4 行 |
| `--latency N` | 外部 RAM 的基础读延迟，默认 1 拍。RV32E、RV64I 需开启缓存。RV64IM 在 `--memory dram` 下默认 40 拍 |
| `--ysyx-icache` | 仅 RV64IM，启用一生一芯 I-cache 握手，响应拍不能接收新请求 |
| `--memory fixed` 或 `--memory dram` | 仅 RV64IM，选择固定延迟或共享通道的开页模型，[其余外存选项](MEMORY.md)可独立设置读写与回填间隔 |
| `--dcache` 或 `--dcache-mib N` | 仅 RV64IM，启用 4 MiB 或显式指定容量，0 关闭，支持 1 至 64 MiB 的 2 次幂 |
| `--dc-latency N` | 仅 RV64IM，数据缓存查询周期数，默认 8，最小 2 |
| `--ram-mib N` | 仅 RV64IM，将物理 RAM 设为 1 至 2048 MiB，需与镜像链接地址和栈位置匹配 |
| `--bp N` | [BTB](BTB.md) 项数，RV64IM 默认 512，RV32E 与 RV64I 默认 32。0 关闭预测 |
| `--no-jal-btb` | 仅 RV64IM。关闭 JAL 预测，保留条件分支预测 |
| `--gshare` | 仅 RV64IM。启用独立两位方向表，需要非零 BTB。默认关闭 |
| `--ghr N` | 启用 Gshare，历史 0 至 32 位，缺省 8。0 只用 PC 索引 |
| `--pht N` | 启用 Gshare，方向表 2 至 65536 项，要求 2 的幂，缺省 4096 |
| `--tournament K` | RV64IM 按 PC 选择基础表或 Gshare，方向表总预算 K 为 1、2、4、8 KiB 之一 |
| `--tage K` | RV64IM 四张带标签历史表与基础表，方向表总预算同上 |
| `--bp-late` | 搭配上述任一多表预测器，第一拍用基础表，第二拍纠正。默认一拍 |
| `--loop N` | 仅 TAGE。增加 N 项向后条件分支循环表，取 1 至 256 的 2 的幂 |
| `--bp-1rw` | 仅 TAGE。训练占用一个方向表查询时隙，默认训练与查询可并行 |
| `--bp-banks B` | TAGE 每表 B 个独立单端口 Bank，B 为 1 至 16 的 2 的幂。按表项低位交织，与 `--bp-1rw` 互斥 |
| `--bp-wbuf D` | 分 Bank 模式下每表共享 D 项训练写缓冲，范围 0 至 8，默认 0。同址合并，读命中转发 |
| `--bp-no-elide` | 分 Bank 模式下禁用内容不变的写消除，保留缓冲内同址合并 |
| `--bp-row-banks` | 分 Bank 模式下改为按 SRAM 行号低位交织 |
| `--bp-xor-banks` | 把表项索引的最低两组 log₂(B) 位异或后选择 Bank，与按行交织互斥 |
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

- [core.hpp](core.hpp) 和 [core.cpp](core.cpp) 实现由上升沿触发的 SystemC 模块。锁步配置的 IF/ID、ID/EX、EX/LS、LS/WB 四个槽位从本拍状态计算下一拍。执行时选择前递或等待，写回处理 CSR 与异常。读仲裁先寄存授权，LSU 优先。取指重定向后仍排空已发出的请求。缓存按四拍填充，读首拍延迟可调。
- [rtl.cpp](rtl.cpp) 使用单独的 RAM 和 RTL 引脚驱动的响应器。两个实例只共享初始镜像内容与测试参数。两者均先经历 31 个复位上升沿。CSV 每行对应一个非复位上升沿，流水线和总线信号在沿前采样，GPR 和 CSR 在沿后比较。空槽 PC、未写回的数据等无效字段归零。GPR 全量参与比较，CSV 仅记录写回增量。数字为十进制。
- `f/d/x` 表示前三个流水线边界，`commit` 表示写回提交。`ar/r/aw/w/b` 表示对应通道完成握手。`grant/owner` 的 0、1、2 分别表示空闲、数据、取指。状态编号见 [core.hpp](core.hpp)。支持串口写及 CLINT 计时器读，NPC 和缓存配置的计时器基址分别为 `0xa0000000`、`0x02000000`。
- 缓存验证取 `ARCH_YSYXSOC` 下的 CPU 顶层并覆盖复位地址，以便共用同一镜像。外部以确定性 RAM 代替 Flash、SDRAM 控制器和其他 SoC 设备。RAM 按整字读和 WSTRB 写，会容忍 RV32E 的 AXI 尺寸问题。没有验证任意 AXI 背压、总线错误、外部中断、完整 SoC 启动、越界寄存器或所有非法编码。逐拍一致仅覆盖已测程序、配置与观测信号，不能证明 ISA 合规性。
