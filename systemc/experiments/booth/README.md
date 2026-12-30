# RV64 乘法器的综合与寄存器间时序

目标是在相同工艺和约束下选择 Booth 编码与流水切分。独立实验只生成测试用 Verilog 和映射网表，CPU RTL 与 SystemC 核均不依赖该目录。

## 实测结论

采用 Nangate Open Cell Library 45 nm 典型角，1.10 V，25 °C。若将 1 GHz 作为这个库上的探索目标，建议优先考虑 **三级 Radix-8**。它在本次测试的三级切分中余量最大，单元面积比三级速度最快的 Radix-4 小约 16%。两者周期只差 15.22 ps，实际布线或工艺角变化可能改变排序。若继续压低周期，当前四级配置中 Radix-4 更快。

| 级数 | Radix-4 周期 | Radix-8 周期 | Radix-4 面积 | Radix-8 面积 |
|---|---:|---:|---:|---:|
| 1 | 1.747 ns | 1.951 ns | 22,275 µm² | 19,573 µm² |
| 2 | 1.148 ns | 1.176 ns | 26,210 µm² | 23,595 µm² |
| 3 | 0.832 ns | 0.816 ns | 32,699 µm² | 27,423 µm² |
| 4 | 0.716 ns | 0.829 ns | 37,043 µm² | 31,165 µm² |

表内使用显式 Kogge-Stone 网络。每个基数各测了四种三级切分，表内列其最小周期，其余级数各测了一种。各列对应同一行速度最优配置的总单元面积，包括输入、输出及内部触发器。未经穷举或自动重定时。全部 18 个配置的结果见 [results.csv](results.csv)。

### 流水切分的影响

下表的切分编号表示在哪些 Dadda 层后插入寄存器。0 表示部分积刚生成。每级时间都含触发器的时钟到输出延时与下一级的建立时间。

| 网表 | 切分位置 | 第一级 | 第二级 | 第三级 | 1 GHz 余量 |
|---|---|---:|---:|---:|---:|
| k4-0-8 | 0、8 | 486 ps | 1,057 ps | 682 ps | −57 ps |
| k8-0-7 | 0、7 | 811 ps | 928 ps | 649 ps | +72 ps |
| k4-1-7 | 1、7 | 632 ps | 832 ps | 810 ps | +168 ps |
| k8-0-6 | 0、6 | 816 ps | 791 ps | 780 ps | +184 ps |

- 第一对按部分积、整棵压缩树、最终加法三段切分。Radix-8 多了 3X 的前缀加法和选择逻辑，第一级较长。压缩树从 8 层减少到 7 层，第二级缩短。
- 第二对把最后一层压缩放到最终加法之前的同一级。Radix-4 还能把第一层压缩提前到部分积级，Radix-8 的第一级已经接近极限。把第一级继续加深到两层压缩时，Radix-8 周期增至 1.057 ns。
- 四级配置只在压缩树中间多切一次。Radix-8 的瓶颈转移到部分积生成级，周期甚至略长于其最佳三级实现。继续加深流水需要重新考虑 3X 的生成位置。

## 结构与测量口径

- 输入为两个 64 位操作数和两个独立的有符号标志，输出完整 128 位积。覆盖 MUL、MULH、MULHU、MULHSU 所需的乘积。MULW 可取低 32 位再符号扩展，此处未计入指令译码、结果选择、前递、使能和 CPU 控制开销。
- 乘数附加符号保护位，Radix-4 有 33 个 Booth 窗口，其中最后一个处理无符号高位修正，Radix-8 有 22 个。负部分积使用反相及补偿位，符号扩展折成列常量。压缩树按列调度全加器和半加器，同层不消费相邻列新产生的进位。Radix-4 目标高度依次为 28、19、13、9、6、4、3、2，Radix-8 从 19 开始。
- 主实验用 `k` 标记，Radix-8 用前缀网络生成共享的 3X，两种基数的末级都是 128 位前缀加法。ABC 按 [prefix.abc](prefix.abc) 映射并插缓冲、调整驱动强度。综合可能重写部分结构。对照组 `r` 同时改用 Verilog 加号和 ABC 默认优化脚本，用于观察整个流程的敏感度。两项因素一起变化，不能单独归因。
- ABC 目标 1000 ps，输入等效驱动 BUF_X1，输出负载 5 fF。OpenSTA 使用 1 ns 理想时钟、50 ps 时钟转换时间、0 时钟不确定度和库内默认线负载模型 `5K_hvratio_1_1`。只统计寄存器到寄存器的最大建立路径。最小周期取 1 ns 减去最差建立余量，频率为其倒数。负余量表示未达到 1 GHz。
- 从输入寄存器采样到结果寄存器捕获相隔 N 个周期。各级每拍都能采样，启动间隔为 1。独立乘法器的吞吐率不等于整核发射能力。测量未覆盖布局布线、时钟树、保持时间签核、多角或真实寄生参数，不能将结果外推到其他节点或据此承诺 3 GHz。

## 复现

使用 Yosys 0.52、yosys-abc、OpenSTA 2.0.17、Python 3 和 GNU Make。可选 Icarus Verilog 12.0。当前云环境执行以下命令。

```bash
cd /workspace/RISCV32/systemc/experiments/booth
source /workspace/.riscv32/env.sh
source /workspace/scratch/booth-tools/env.sh
make -j3 report
make -j2 iverilog-check
```

其他机器在安装工具后直接执行两条 make 命令。默认从 [OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/tree/master/flow/platforms/nangate45) 获取 Liberty 文件并检查 SHA-256。也可以设置 `LIBERTY` 为同一文件的绝对路径。工具版本或工艺库变更后使用 `make -B` 强制重建。

- `make build/k8-0-6/done` 单独跑一组。可替换编码和切分位置，例如 `k4-1-7`。
- `build/<配置>/` 保存 design.v、mapped.v、synth.log、check.log、sta.log、critical.rpt 和各级 stageN.rpt。新结果汇总至 `build/results.csv`，用 `diff -u results.csv build/results.csv` 与此次记录比对。
- [check.py](check.py) 从映射后的 Verilog 和 Liberty 真值逻辑独立求值。每份网表检查 4,836 组边界、单比特和定种子随机输入，以 Python 整数乘法为参考，同时检查各数据通路经过的触发器级数。该检查未做穷尽证明。可选的 Icarus 测试在两组推荐的三级网表上连续每拍送入一组输入，用 32 组数据检查流水时序和输出。

触发器驱动和不同前缀加法器的比较见[触发器与加法器选型](balance/README.md)。
