"""P5 原生 Icarus 仿真评测：目录或 ZIP，默认全题 24 点，JSON/实时回调。"""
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

ROOT=Path(__file__).resolve().parent
import sys
if str(Path(__file__).resolve().parents[1]) not in sys.path:sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
BACKEND_ALIAS={'wasm':'icarus','native':'icarus'}

LINE=re.compile(r'^(?:\d+\s*)?@([0-9a-fxz]+):\s*([*$])\s*([0-9a-fxz]+)\s*<=\s*([0-9a-fxz]+)$',re.I)
NAMES={'AC':'ACCEPTED','WA':'WRONG ANSWER','TLE':'TIME LIMIT EXCEEDED','CE':'COMPILE ERROR','RE':'RUNTIME ERROR'}


def manifest():return json.loads((ROOT/'cases.json').read_text(encoding='utf-8'))


def parse(raw):
    m=LINE.match(raw.strip())
    if not m:return None
    pc,kind,addr,value=m.groups()
    if re.search('[xz]',pc+addr+value,re.I):return kind,'UNKNOWN '+raw.strip()
    if kind=='$' and not addr.isdecimal():return kind,'INVALID REGISTER LOG '+raw.strip()
    return kind,f'@{int(pc,16):08x}: {kind}{int(addr,10) if kind=="$" else format(int(addr,16),"08x")} <= {int(value,16):08x}'


def _evaluate(expected,output,returncode=0,timed_out=False):
    actual=[parse(line) for line in output.splitlines()]
    actual=[x for x in actual if x]
    # M 和 W 可以在不同周期交错；分别比较两条有序的体系结构事件流。
    # 保留每条流内部顺序和每个事件的 PC，任何错写、漏写、重复写均不能被掩盖。
    for kind in ('$', '*'):
        want=[line for line in expected if parse(line)[0]==kind]
        got=[line for k,line in actual if k==kind]
        for index,(a,b) in enumerate(zip(want,got)):
            if a!=b:return dict(status='WA',message='写入行为不一致',stream=kind,index=index+1,expected=a,actual=b)
        if len(got)>len(want):return dict(status='WA',message='出现多余写入',stream=kind,index=len(want)+1,expected='无后续写入',actual=got[len(want)])
    if 'JUDGE_UNKNOWN' in output or 'JUDGE_BAD_ADDRESS' in output:
        return dict(status='WA',message=next(line for line in output.splitlines() if 'JUDGE_UNKNOWN' in line or 'JUDGE_BAD_ADDRESS' in line))
    if timed_out:return dict(status='TLE',message='仿真进程超过墙钟时间上限')
    if returncode:return dict(status='RE',message='仿真异常退出',detail=output[-3000:])
    for kind in ('$', '*'):
        want=[line for line in expected if parse(line)[0]==kind]
        got=[line for k,line in actual if k==kind]
        if len(got)<len(want):
            # 周期到期且已有前缀正确，判 TLE；自行提前结束仿真却少日志判 WA。
            limit='JUDGE_LIMIT' in output
            return dict(status='TLE' if limit else 'WA',message='周期上限内未完成' if limit else '仿真提前结束，缺少写入',
                        stream=kind,index=len(got)+1,expected=want[len(got)],actual='未发生')
    if 'JUDGE_DONE' not in output:return dict(status='TLE' if 'JUDGE_LIMIT' in output else 'RE',message='未观察到完成标记')
    m=re.search(r'JUDGE_DONE cycles=(\d+)',output)
    return dict(status='AC',message='Accepted.',cycles=int(m.group(1)))


def evaluate(expected,output,returncode=0,timed_out=False):
    marker=expected[-1] if expected else None
    completed=any(parse(line) and parse(line)[1]==marker for line in output.splitlines())
    normalized=output.replace('JUDGE_END','JUDGE_DONE' if completed else 'JUDGE_LIMIT')
    result=_evaluate(expected,normalized,returncode,timed_out)
    if result['status']=='AC':
        for line in output.splitlines():
            item=parse(line)
            if item and item[1]==marker:
                prefix=re.match(r'^(\d+)',line.strip())
                if prefix:result['completion_log_time']=prefix.group(1)
                break
    return result


def load_cases(spec,encoding='practice',case_ids=None):
    cases=[]
    for case in spec['cases']:
        if case_ids and case['id'] not in case_ids:continue
        root=ROOT/spec['path']/case['id']
        cases.append(dict(id=case['id'],title=case['title'],budget=case['cycles'],
                          code=root/('code_original.txt' if encoding=='original' else 'code.txt'),
                          plusargs=['+budget='+str(case['cycles'])],
                          expected_lines=(root/'expected.log').read_text().splitlines(),listing=root/'program.lst'))
    return cases


def judge(problem,source,encoding='practice',case_ids=None,on_result=None,timeout=20,save=True,defines=(),backend=None,cases=None,label=None):
    from core.engine import run_suite
    from core.diagnose import load_listing
    if cases is None:
        spec=manifest().get(problem.upper())
        if not spec:raise ValueError('题号不存在')
        problem=spec['id']
        if encoding=='original' and not spec['original']:raise ValueError('本题没有已核实的原平台编码')
        cases=load_cases(spec,encoding,case_ids)
    if not cases:raise ValueError('没有选中的测试点')
    return run_suite('P5',label or problem,source,cases,ROOT/'p5_judge_tb.v','p5_judge_tb',
                     lambda case,output,rc,timed_out:evaluate(case['expected_lines'],output,rc,timed_out),
                     backend=BACKEND_ALIAS.get(backend,backend),on_result=on_result,save=save,timeout=timeout,
                     defines=defines,encoding=encoding,listing_for=lambda case:load_listing(case.get('listing')),
                     record_root=ROOT/'runs')


def main():
    import argparse
    from core.engine import print_result
    parser=argparse.ArgumentParser(description='P5 逐点仿真评测')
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
