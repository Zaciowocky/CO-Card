"""P2 MIPS 汇编评测：用随包的 MARS 4.5 运行学生程序，和 Python 参考答案比较输出。"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import importlib.util as _ilu  # noqa: E402
_spec = _ilu.spec_from_file_location("cocard_p2_problems", ROOT / "problems.py")
P = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(P)

MARS = ROOT.parent / "p3" / "lib" / "Mars4_5.jar"
SUFFIXES = (".asm", ".s", ".txt", "")
SEED = 2026


def find_java():
    sys.path.insert(0, str(ROOT.parent / "p3"))
    spec = __import__("importlib.util").util.spec_from_file_location("p3_judge_for_java", ROOT.parent / "p3" / "judge.py")
    module = __import__("importlib.util").util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        return module.find_java()
    except RuntimeError:
        raise RuntimeError("未找到 Java 8 或更高版本；P2 用 MARS 运行汇编程序，需要 Java。")


def cases_of(pid, seed=SEED):
    prob = P.BY_ID[pid]
    rng = random.Random(f"{pid}-{seed}")
    out = []
    for cid, title, text in prob["gen"](rng):
        out.append(dict(id=cid, title=title, input=text, expected=prob["solve"](text)))
    return out


def manifest():
    data = {}
    for p in P.PROBLEMS:
        sample_in, sample_out = p["sample"]
        data[p["id"]] = {
            "id": p["id"], "name": p["name"], "title": p["title"], "stage": "P2", "group": p["group"], "kind": "asm",
            "format": p["title"], "description": p["description"], "io": p["io"], "other": p.get("other", ""),
            "sample_in": sample_in, "sample_out": sample_out, "source": p["source"], "steps": p["steps"],
            "compare": p["compare"],
            "cases": [{"id": c[0], "title": c[1], "cycles": p["steps"]} for c in p["gen"](random.Random(f"{p['id']}-{SEED}"))],
        }
    return data


def case_text(pid, cid, kind):
    for c in cases_of(pid):
        if c["id"] == cid:
            return c["input"] if kind in ("input", "asm", "code") else c["expected"]
    raise KeyError(cid)


RESULT_PROMPT = re.compile(r"^\s*The result is:?[ \t]*\n?", re.I)


def normalize(text, mode, pid):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if pid == "L02":
        text = RESULT_PROMPT.sub("", text, count=1)
    if mode == "tokens":
        return text.split()
    lines = [line.rstrip() for line in text.split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return lines


def compare(expected, actual, mode, pid):
    want, got = normalize(expected, mode, pid), normalize(actual, mode, pid)
    unit = "行" if mode == "lines" else "个数"
    for i, (w, g) in enumerate(zip(want, got)):
        if w != g:
            return dict(status="WA", message=f"第 {i + 1} {unit}不一致", index=i + 1, expected=w, actual=g)
    if len(got) > len(want):
        return dict(status="WA", message="输出多了内容", index=len(want) + 1, expected="（没有了）", actual=got[len(want)])
    if len(got) < len(want):
        return dict(status="WA", message="输出少了内容", index=len(got) + 1, expected=want[len(got)], actual="（没有了）")
    return None


def mars(java, source, steps, stdin="", assemble_only=False, timeout=60):
    env = {k: v for k, v in os.environ.items() if k not in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS")}
    command = [java, "-Djava.awt.headless=true", "-jar", str(MARS), "nc", "me", "mc", "CompactDataAtZero"]
    command += ["a"] if assemble_only else ["ic", str(steps)]
    command.append(str(source))
    try:
        proc = subprocess.run(command, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, env=env, cwd=str(Path(source).parent))
        return proc.stdout, proc.stderr, False
    except subprocess.TimeoutExpired as error:
        out = error.stdout.decode("utf-8", "replace") if isinstance(error.stdout, bytes) else (error.stdout or "")
        return out, "", True


def clean_err(err):
    return "\n".join(line for line in err.splitlines() if not line.startswith("Picked up ")).strip()


def run_case(java, source, prob, case):
    started = time.time()
    out, err, timed = mars(java, source, prob["steps"], case["input"])
    err = clean_err(err)
    ms = int((time.time() - started) * 1000)
    base = dict(id=case["id"], title=case["title"], ms=ms, budget=prob["steps"])
    count = None
    tail = err.strip().splitlines()
    if tail and tail[-1].strip().isdigit():
        count = int(tail[-1].strip())
    if count is not None:
        base["cycles"] = count
    if timed:
        return dict(base, status="TLE", message="MARS 运行超过墙钟时间上限（60 秒）", detail=out[-2000:])
    if "maximum step limit" in err:
        return dict(base, status="TLE", message=f"超过步数限制 {prob['steps']:,}", detail=(out[-1500:] + "\n" + err)[-3000:])
    if "Runtime exception" in err or "Processing terminated due to errors" in err:
        first = next((line for line in err.splitlines() if "exception" in line.lower() or line.startswith("Error")), err[:300])
        message = re.sub(r"^Error in .*? line (\d+): Runtime exception at (0x[0-9a-f]+): ", r"第 \1 行（PC=\2）运行时异常：", first)
        return dict(base, status="RE", message=message, detail=err[-3000:])
    diff = compare(case["expected"], out, prob["compare"], prob["id"])
    if diff:
        return dict(base, **diff, detail=out[-4000:])
    return dict(base, status="AC", message="Accepted.")


def resolve_source(source):
    source = Path(source).resolve()
    if source.is_dir():
        files = [p for p in source.iterdir() if p.is_file() and p.suffix.lower() in SUFFIXES and p.name != "meta.json"]
        if len(files) != 1:
            raise ValueError("P2 需要且只需要一个汇编源文件（.asm）")
        source = files[0]
    if not source.is_file():
        raise ValueError("找不到汇编源文件：" + str(source))
    return source


def judge(problem, source, on_result=None, seed=SEED, workers=2):
    pid = problem.upper()
    if pid not in P.BY_ID:
        raise ValueError("题号不存在")
    prob = P.BY_ID[pid]
    source = resolve_source(source)
    java = find_java()
    started = time.time()
    # MARS 遇到非 ASCII 注释偶尔会出问题：统一按 UTF-8 读入后另存一份
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="cocard_p2_"))
    work = tmp / "main.asm"
    raw = source.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("gbk", "replace")
    work.write_text(text, encoding="utf-8")
    cases = cases_of(pid, seed)
    results = []
    try:
        out, err, _ = mars(java, work, 0, assemble_only=True)
        err = clean_err(err)
        if "Error" in err:
            msg = next((line for line in err.splitlines() if line.startswith("Error")), err[:300])
            msg = re.sub(r"^Error in .*? line (\d+) column (\d+): ", r"第 \1 行第 \2 列：", msg)
            for c in cases:
                item = dict(id=c["id"], title=c["title"], status="CE", message="汇编失败：" + msg, detail=err[-3000:])
                results.append(item)
                if on_result:
                    on_result(item)
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(run_case, java, work, prob, c) for c in cases]
                for f in futures:
                    item = f.result()
                    results.append(item)
                    if on_result:
                        on_result(item)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(r["status"] == "AC" for r in results)
    return dict(problem=pid, encoding="practice", backend="mars", results=results, passed=passed, total=len(results),
                seconds=round(time.time() - started, 3), record="")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="P2 MIPS 汇编评测（MARS）")
    parser.add_argument("problem")
    parser.add_argument("source")
    args = parser.parse_args()
    result = judge(args.problem, args.source,
                   on_result=lambda r: print(r["id"], r["status"], r.get("message", ""), r.get("cycles", "")))
    print(f"通过 {result['passed']} / {result['total']}，用时 {result['seconds']} 秒")
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
