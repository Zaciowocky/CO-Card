"""P4 逐点仿真评测：加指令练习与 2025 真题（wasm / native）。"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parent
import sys
if str(Path(__file__).resolve().parents[1]) not in sys.path:sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
BACKEND_ALIAS={'wasm':'icarus','native':'icarus'}

LINE = re.compile(r"^(?:\d+\s*)?@([0-9a-fxz]+):\s*([*$])\s*([0-9a-fxz]+)\s*<=\s*([0-9a-fxz]+)$", re.I)
NAMES = {"AC": "ACCEPTED", "WA": "WRONG ANSWER", "TLE": "TIME LIMIT EXCEEDED", "CE": "COMPILE ERROR", "RE": "RUNTIME ERROR"}


def manifest():
    return json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))


def parse(raw):
    match = LINE.match(raw.strip())
    if not match:
        return None
    pc, kind, location, value = match.groups()
    if re.search("[xz]", pc + location + value, re.I):
        return ("UNKNOWN", "出现未知值：" + raw.strip())
    if kind == "$":
        register = int(location, 10)
        if register == 0:
            return None
        return (kind, f"@{int(pc, 16):08x}: ${register} <= {int(value, 16):08x}")
    return (kind, f"@{int(pc, 16):08x}: *{int(location, 16):08x} <= {int(value, 16):08x}")


def evaluate(expected_lines, output, returncode=0, timed_out=False):
    expected = [item for item in (parse(line) for line in expected_lines) if item]
    actual = []
    for line in output.splitlines():
        item = parse(line)
        if not item:
            continue
        if item[0] == "UNKNOWN":
            return dict(status="WA", message=item[1])
        actual.append(item)

    if not actual and expected:
        return dict(status="WA", message="没有检测到写入日志；请让 CPU 按课程格式输出，或保留 regwrite/RegAddr/RegData/Memwrite/addr/WD/pc 等标准信号")

    for index, (want, got) in enumerate(zip(expected, actual)):
        if want != got:
            return dict(status="WA", message="写入行为不一致", index=index + 1, expected=want[1], actual=got[1])
    if len(actual) > len(expected):
        return dict(status="WA", message="出现多余写入", index=len(expected) + 1, expected="无后续写入", actual=actual[len(expected)][1])
    if timed_out:
        return dict(status="TLE", message="仿真进程超过墙钟时间上限")
    if returncode:
        return dict(status="RE", message="仿真异常退出", detail=output[-3000:])
    if len(actual) < len(expected):
        limit = "JUDGE_END" not in output
        return dict(status="TLE" if limit else "WA", message="周期上限内未完成" if limit else "仿真提前结束，缺少写入",
                    index=len(actual) + 1, expected=expected[len(actual)][1], actual="未发生")
    if "JUDGE_END" not in output:
        return dict(status="TLE", message="未观察到结束标记")
    match = re.search(r"JUDGE_END cycles=(\d+)", output)
    return dict(status="AC", message="Accepted.", cycles=int(match.group(1)) if match else None)


def prints_write_log(sources):
    for path in sources:
        text = path.read_text(encoding="utf-8", errors="replace")
        if re.search(r'\$display\s*\(\s*"[^"]*@[^"]*<=', text):
            return True
    return False


def top_can_be_probed(sources):
    top = ""
    for path in sources:
        text = path.read_text(encoding="utf-8", errors="replace")
        match = re.search(r"\bmodule\s+mips\b(.*?)\bendmodule\b", text, re.S)
        if match:
            top = match.group(1)
            break
    if not top:
        return False
    names = ("regwrite", "RegAddr", "RegData", "Memwrite", "addr", "WD", "pc")
    return all(re.search(r"\b" + name + r"\b", top) for name in names)


PROBE_TB = """`timescale 1ns/1ps
module p4_probe_tb;
    reg clk = 1'b0;
    reg reset = 1'b1;
    integer budget;
    mips dut(.clk(clk), .reset(reset));
    always #5 clk = ~clk;
    initial if ($test$plusargs("vcd")) begin $dumpfile("wave.vcd"); $dumpvars; end
    always @(posedge clk) begin
        if (!reset) begin
            if (dut.regwrite && dut.RegAddr != 0) $display("@%h: $%0d <= %h", dut.pc, dut.RegAddr, dut.RegData);
            if (dut.Memwrite) $display("@%h: *%h <= %h", dut.pc, dut.addr, dut.WD);
        end
    end
    initial begin
        if (!$value$plusargs("budget=%d", budget)) budget = 400;
        repeat (2) @(posedge clk);
        @(negedge clk);
        reset = 1'b0;
        repeat (budget) @(posedge clk);
        #1;
        $display("JUDGE_END cycles=%0d", budget);
        $finish;
    end
endmodule
"""


def load_cases(spec,encoding='practice',case_ids=None):
    cases=[]
    for case in spec['cases']:
        if case_ids and case['id'] not in case_ids:continue
        root=ROOT/spec['path']/case['id']
        cases.append(dict(id=case['id'],title=case['title'],budget=case['cycles'],code=root/'code.txt',
                          plusargs=['+budget='+str(case['cycles'])],
                          expected_lines=(root/'expected.log').read_text(encoding='utf-8-sig').splitlines(),
                          listing=root/'listing.txt'))
    return cases


def tb_factory(units,work):
    if not prints_write_log(units) and top_can_be_probed(units):
        tb=work/'p4_probe_tb.v';tb.write_text(PROBE_TB,encoding='utf-8')
        return tb,'p4_probe_tb'
    return None


def judge(problem,source,encoding='practice',case_ids=None,on_result=None,timeout=20,save=True,defines=(),backend=None,cases=None,label=None):
    from core.engine import run_suite
    from core.diagnose import load_listing
    if encoding!='practice':raise ValueError('P4 只有练习编码')
    if cases is None:
        spec=manifest().get(problem.upper())
        if not spec:raise ValueError('题号不存在')
        problem=spec['id']
        cases=load_cases(spec,encoding,case_ids)
    if not cases:raise ValueError('没有选中的测试点')
    return run_suite('P4',label or problem,source,cases,ROOT/'p4_judge_tb.v','p4_judge_tb',
                     lambda case,output,rc,timed_out:evaluate(case['expected_lines'],output,rc,timed_out),
                     backend=BACKEND_ALIAS.get(backend,backend),on_result=on_result,save=save,timeout=timeout,
                     defines=defines,encoding=encoding,tb_factory=tb_factory,
                     listing_for=lambda case:load_listing(case.get('listing')),record_root=ROOT/'runs')


def main():
    import argparse
    from core.engine import print_result
    parser=argparse.ArgumentParser(description='P4 逐点仿真评测')
    parser.add_argument('problem');parser.add_argument('source')
    parser.add_argument('--encoding',choices=['practice','original'],default='practice')
    parser.add_argument('--case',nargs='+',dest='cases');parser.add_argument('--json',dest='json_path')
    parser.add_argument('--backend',choices=['icarus','ise-icarus'],default=None)
    args=parser.parse_args()
    result=judge(args.problem,args.source,args.encoding,args.cases,on_result=print_result,backend=args.backend)
    print(f"通过 {result['passed']} / {result['total']}（{result['backend']}，{result['seconds']} 秒），记录：{result['record']}")
    if args.json_path:Path(args.json_path).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if result['passed']==result['total'] else 1


if __name__=='__main__':raise SystemExit(main())
