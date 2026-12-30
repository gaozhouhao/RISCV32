"""Produce a self-contained, offline view of the validated sweep."""
import csv
from pathlib import Path

OUT = Path("build/int06")
NAMES = {"bzip2": "bzip2", "sjeng": "Sjeng", "glpk": "GLPK", "lua": "Lua", "x264": "x264"}
CONFIG = {"base": "基线", "dc4": "D-cache 4 拍", "bp512": "预测表 512 项",
          "ic64": "I-cache 64 KiB", "read20": "外存读 20 拍", "dc1m": "D-cache 1 MiB"}
GROUPS = [
    ("发射", "#18755b", ["issue"]),
    ("等加载结果", "#e9aa3d", ["load_raw"]),
    ("访存时执行队列满", "#c36043", ["queue_mem"]),
    ("取指回填", "#427aab", ["refill"]),
    ("重定向恢复", "#8062a1", ["branch_recovery", "jump_recovery"]),
    ("其余", "#afbabb", ["front", "queue_ex", "md_raw", "div_busy", "other"]),
]


def table(header, body):
    head = "".join(f"<th>{name}</th>" for name in header)
    rows = "".join("<tr>"+"".join(f"<td>{cell}</td>" for cell in row)+"</tr>" for row in body)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>'


def panel(name, data, label_name, baseline):
    rows, bars, events, cache, branches = [], [], [], [], []
    jumps = []
    for program, label in NAMES.items():
        r = data[program, name]
        n = lambda key: int(r[key])
        cycles = n("cycles")
        pct = lambda key: 100*n(key)/cycles
        speed = int(data[program, baseline]["cycles"])/cycles
        rows.append([label, f'{float(r["ipc"]):.4f}', f'{n("retired"):,}', f'{cycles:,}',
                     f'{(speed-1)*100:+.2f}%', f'{pct("dc_lookup"):.2f}%', f'{pct("dc_extra"):.2f}%'])
        if name in ("l1d", "l1d-blocking"):
            cache.append([label, f'{100*n("dc_hits")/(n("dc_hits")+n("dc_misses")):.4f}%',
                          f'{n("dc_misses"):,}', f'{n("dc_writebacks"):,}', f'{n("l2_hits"):,}',
                          f'{n("l2_misses"):,}', f'{n("l2_writebacks"):,}'])
        if name.startswith("btb"):
            branches.append([label, f'{100*n("btb_hits")/n("branches"):.2f}%',
                             f'{n("mispred")-n("btb_hit_mispred"):,}', f'{n("btb_hit_mispred"):,}',
                             f'{n("jal"):,}', f'{n("returns"):,}',
                             f'{n("jumps")-n("jal")-n("returns"):,}'])
        if name.startswith("jal_"):
            jumps.append([label, f'{n("jal"):,}', f'{n("jal_btb_hits"):,}',
                          f'{n("jal_redirects"):,}', f'{n("jumps")-n("jal"):,}',
                          f'{n("mispred"):,}', f'{n("redirects"):,}'])
        segments = []
        for title, color, keys in GROUPS:
            share = sum(map(pct, keys))
            text = f"{share:.1f}%" if share >= 9 else ""
            segments.append(f'<span title="{title} {share:.3f}%" style="width:{share}%;background:{color}">{text}</span>')
        bars.append(f'<div class="row"><b>{label}</b><div class="bar">{"".join(segments)}</div></div>')
        events.append([label, r["i_mpki"], r["d_mpki"], r["branch_mpki"],
                       f'{100*n("mispred")/n("branches"):.2f}%', f'{pct("jump_recovery"):.2f}%',
                       f'{n("multiplies"):,}', f'{n("divides"):,}', f'{pct("md_raw")+pct("div_busy"):.3f}%'])
    legend = "".join(f'<span><i style="background:{color}"></i>{text}</span>' for text, color, _ in GROUPS)
    detail = ""
    if cache:
        detail = "<h2>两级缓存的流量</h2>" + table(
            ["程序","L1 命中率","L1 缺失","L1 回写","L2 需求命中","L2 需求缺失","L2 回写"], cache)
    if branches:
        detail = "<h2>条件分支与无条件跳转</h2>" + table(
            ["程序", "条件分支标签命中率", "未命中且误判", "命中仍误判", "JAL", "典型返回", "其余 JALR"], branches)
    if jumps:
        detail = "<h2>控制流事件</h2>" + table(
            ["程序", "JAL", "JAL 命中", "JAL 重定向", "JALR 重定向", "条件分支误判", "总重定向"], jumps)
    return f"""<section class="{name}">
    <h2>{label_name} · 提交与访存</h2>
    {table(["程序","IPC","提交指令","周期","相对基线","查询期间未提交","缺失处理占时"], rows)}
    {detail}
    <h2>每拍一个发射机会</h2><div class="legend">{legend}</div>{"".join(bars)}
    <p>色块按总周期归一，悬停查看细分比例。译码受阻优先统计队列满，再看数据依赖。译码为空时先统计取指回填，再统计重定向恢复。图中各项互斥，与上表的访存占时有重叠。</p>
    <h2>缓存、控制流和乘除法</h2>
    {table(["程序","I 缺失 MPKI","D 缺失 MPKI","分支误判 MPKI","条件分支误判率","跳转恢复占时","乘法","除法及余数","乘除依赖与忙"], events)}
    <p>MPKI 以每千条提交指令为单位。取指计入推测路径。最后一列统计等待乘除结果或除法器忙且没有先归入队列满的发射机会。</p>
    </section>"""


def write_report(l1d=False, btb=False, jal=False):
    stem = "jal" if jal else "btb" if btb else "l1d" if l1d else None
    source = f"{stem}.csv" if stem else "runs.csv"
    target = f"{stem}.html" if stem else "report.html"
    with (OUT/source).open() as f:
        data = {(row["program"], row["variant"]): row for row in csv.DictReader(f)}
    modes = CONFIG
    initial = baseline = "base"
    setup = "基线使用 32 KiB 流水 I-cache、32 项预测表、4 MiB 阻塞式 D-cache、8 拍查询和 40 拍外存基础读延迟。"
    intro = "每组只改一项，主频保持不变。4 拍缓存为敏感性假设。"
    if l1d:
        modes = {"base": "原 4 MiB 缓存", "l1d-blocking": "两拍阻塞式 L1", "l1d": "两拍流水式 L1"}
        initial = "l1d"
        intro = "两种 L1 均为 32 KiB 八路，沿用 4 MiB 缓存作为 L2。流水模式允许连续命中时每拍接收一次请求。"
        overview = []
        for key, title in modes.items():
            rows = [data[p, key] for p in NAMES]
            cycles = sum(int(r["cycles"]) for r in rows)
            count = sum(int(r["retired"]) for r in rows)
            if key == "base":
                base = cycles
            overview.append([title, f"{cycles:,}", f"{count/cycles:.4f}", f"{base/cycles:.3f}×"])
        intro += "</p>" + table(["配置", "五项总周期", "合计 IPC", "加速比"], overview)
        intro += "<p>IPC 按总提交数除以总周期计算。查询期间未提交只统计没有旧指令同时提交的周期。"
    if btb:
        modes = {v: f'{r["bp"]} 项' for (_, v), r in data.items()}
        initial, baseline = "btb512", "btb32"
        setup = "32 KiB 流水 I-cache、两拍流水 L1D、4 MiB L2 和 DRAM 保持不变。"
        intro = "只改变直接映射 BTB 的容量，每项仍带两位方向计数器。所有容量按相同的取指周期估算。"
        overview = []
        base_cycles = sum(int(data[p, baseline]["cycles"]) for p in NAMES)
        for key, label in modes.items():
            def total(field):
                return sum(int(data[p, key][field]) for p in NAMES)
            cycles, count, misses = total("cycles"), total("retired"), total("mispred")
            overview.append([label, f"{cycles:,}", f"{count/cycles:.5f}",
                             f"{100*(base_cycles/cycles-1):+.3f}%", f"{misses:,}",
                             f'{100*misses/total("branches"):.3f}%', f"{1000*misses/count:.3f}"])
        intro += "</p>" + table(["BTB", "总周期", "IPC", "相对 32 项", "条件分支误判", "误判率", "MPKI"], overview)
        intro += "<p>仅统计实际执行的条件分支。未命中时预测顺序执行。JAL 和 JALR 始终重定向，单独计数。"
    if jal:
        modes = {"jal_off": "仅条件分支", "jal_on": "条件分支和 JAL"}
        initial, baseline = "jal_on", "jal_off"
        setup = "两组均使用 512 项直接映射 BTB、32 KiB 流水 I-cache、两拍流水 L1D、4 MiB L2 和 DRAM。"
        intro = "启用 JAL 后与条件分支共享表项。JALR 保持执行时重定向。"
        overview = []
        base_cycles = sum(int(data[p, baseline]["cycles"]) for p in NAMES)
        for key, label in modes.items():
            def total(field):
                return sum(int(data[p, key][field]) for p in NAMES)
            cycles = total("cycles")
            overview.append([label, f'{cycles:,}', f'{total("retired")/cycles:.5f}',
                             f'{100*(base_cycles/cycles-1):+.3f}%', f'{total("jal_redirects"):,}',
                             f'{total("mispred"):,}', f'{total("redirects"):,}'])
        intro += "</p>" + table(["预测范围", "总周期", "IPC", "相对基线", "JAL 重定向", "条件分支误判", "总重定向"], overview)
        intro += "<p>合计 IPC 按总提交数除以总周期计算。JAL 命中按取指时的标签匹配计数。"
    switches = "".join(f'<input type="radio" name="mode" id="{k}" {"checked" if k==initial else ""}>'
                       f'<label for="{k}">{v}</label>' for k, v in modes.items())
    rules = "".join(f"#{k}:checked ~ section.{k}{{display:block}}" for k in modes)
    page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>RV64IM 周期分析</title><style>
    *{box-sizing:border-box}body{margin:0;background:#f2f5f2;color:#193238;font:15px/1.65 system-ui,sans-serif}
    main{max-width:1160px;margin:24px auto;padding:3vw;background:white;border-top:5px solid #18755b}
    h1{margin:0 0 6px;font-size:clamp(24px,4vw,36px)}h2{font-size:19px;margin:28px 0 12px}
    small{color:#18755b;font-weight:700;letter-spacing:2px}p{color:#486065;font-size:14px}
    section{display:none}input{position:absolute;opacity:0}label{display:inline-block;padding:7px 13px;
    margin:4px 5px 0 0;border:1px solid #b9ccc9;border-radius:6px;cursor:pointer}
    input:checked+label{background:#174c46;color:white}input:focus-visible+label{outline:3px solid #e9aa3d}
    .scroll{overflow:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;white-space:nowrap}
    th,td{text-align:right;padding:9px 10px;border-bottom:1px solid #dde5e4}th{background:#edf3f2;font-size:13px}
    th:first-child,td:first-child{text-align:left;font-weight:700}tbody tr:hover{background:#f9f6ec}
    .legend,.row,.bar{display:flex;align-items:center}.legend{gap:14px;flex-wrap:wrap;font-size:13px;margin-bottom:14px}
    i{display:inline-block;width:11px;height:11px;margin-right:5px;border-radius:2px}.row{margin:8px 0}
    .row b{width:68px}.bar{flex:1}.bar span{color:white;text-align:center;line-height:30px;font-size:12px;font-weight:bold}
    .bar span:nth-child(2){color:#382f1f}@media(max-width:580px){.bar span{font-size:0}main{margin:0}td{font-size:13px}}
    """ + rules + """</style><main><small>RV64IM / SYSTEMC</small><h1>五个整数负载的逐周期分析</h1>
    <p>点击参数切换实测结果。""" + setup + intro + """</p>
    """ + switches + "".join(panel(k, data, label, baseline) for k, label in modes.items()) + """
    <hr><p>计时覆盖 bzip2 压缩与解压、Sjeng 深度 3 走法枚举、GLPK 最小费用流、Lua 脚本编译执行、x264 像素块搜索。
    输入规模和程序均独立于 SPEC CPU2006。点击参数只查看已完成的仿真。</p></main></html>"""
    (OUT/target).write_text(page, encoding="utf-8")


if __name__ == "__main__":
    write_report()
