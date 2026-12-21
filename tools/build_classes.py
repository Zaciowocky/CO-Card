"""把 problem_pack 里每道新指令题编译成课程 MARS 可导入的 .class，放进 problem_pack/classes/（随发布包一起发，
同学下载不需要 JDK）。

    python tools/build_classes.py                         # 只生成、编译
    python tools/build_classes.py --check Mars_CO.jar     # 再用课程 MARS 逐题核对：MARS 加载 class 跑出的写入轨迹
                                                          # 必须和 CO Card 参考模型完全一致，否则失败
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import classgen, classcheck, custom, instgen  # noqa: E402
from core.userprob import _meta, _strip_meta  # noqa: E402


# 和 MARS 自带指令同名：导入后汇编器仍先匹配自带的那条，class 实际用不上
# MARS 的模板不能以负数立即数开头，lwso 在 MARS 里多写一个 $31（本题 rt 字段固定 11111）
NOTE = {"P5-Q03": "MARS 的指令模板不支持第一个操作数是立即数，所以在 MARS 里要写成 lwso $31, offset(base)，"
                  "第一个寄存器必须写 $31（本题 rt 字段固定为 11111）；语义不变，仍然只读写 $31。"}
CONFLICT = {"P6-Q05": "msub", "P6-Q07": "clz", "P6-Q24": "madd"}


def official_codes(stage, pid):
    """内置题原评测的测试程序：P4 取题目自带测试点，P5/P6 用 make_cases 重新生成（发布包不带 tests）。"""
    import glob
    import importlib
    codes = []
    if stage == "P4":
        for d in sorted(glob.glob(str(ROOT / "p4" / "*" / "tests" / pid / "*"))):
            words = [int(x, 16) for x in Path(d, "code.txt").read_text().split()]
            while words and words[-1] == 0:
                words.pop()
            # 最后一条是 beq 自环，去掉；MARS 跑到程序末尾自然结束
            codes.append((Path(d).name, {0x3000 + 4 * i: w for i, w in enumerate(words[:-1])}))
        return codes
    sys.path.insert(0, str(ROOT / stage.lower()))
    for m in ("problems", "model", "make_cases"):
        sys.modules.pop(m, None)
    problems, model, mk = (importlib.import_module(m) for m in ("problems", "model", "make_cases"))
    sys.path.pop(0)
    spec = problems.BY_ID[pid]
    legacy = json.loads((ROOT / "p5" / "legacy_cases.json").read_text(encoding="utf-8")) if stage == "P5" else {}
    for k in range(24):
        if stage == "P5" and pid[0] in "MX":
            words = legacy[pid][k]["words"]
        elif stage == "P6" and pid in ("Q25", "Q26", "Q27"):
            words = mk.exam_20261123(spec, k).encode()
        else:
            gen = {"alu": mk.arithmetic, "alui": mk.arithmetic, "load": mk.memory, "store": mk.memory,
                   "branch": mk.branch}.get(spec["kind"]) or mk.mdu
            words = gen(spec, k).encode()
        finish = model.reference(words, pid)["finish_pc"]
        codes.append((f"原测试 {k + 1:02d}", {0x3000 + 4 * i: w for i, w in enumerate(words) if 0x3000 + 4 * i <= finish}))
    return codes


def build_builtin(out, args, failed):
    """内置 P4–P6 题：problem_pack/builtin/<阶段>/<题号>.py 是参考语义的出题写法版本
    （tools/check_builtin_dsl.py 负责保证它和原评测逐个测试点一致）。"""
    result = {}
    for path in sorted((ROOT / "problem_pack" / "builtin").glob("P*/*.py")):
        stage, pid = path.parent.name, path.stem
        key = f"{stage}-{pid}"
        decl = path.read_text(encoding="utf-8-sig")
        title = decl.splitlines()[0].lstrip("# ").strip()
        info = classgen.generate(decl, description=title)
        name = info["name"]
        sub = out / "builtin" / key
        sub.mkdir(parents=True)
        (sub / f"{name}.class").write_bytes(classgen.compile_java(name, info["java"]))
        (sub / f"{name}.java").write_text(info["java"], encoding="utf-8")
        entry = dict(name=name, template=info["template"], encoding=info["encoding"], format=info["format"],
                     source=f"{stage}/{pid}.py")
        if key in NOTE:
            entry["warn"] = NOTE[key]
        if key in CONFLICT:
            entry["warn"] = (f"MARS 自带一条同名的 {name}（编码和本题不同）。导入的指令排在自带指令后面，汇编时 {name} "
                             f"仍会按 MARS 自带的编码出码；本题语义和 MARS 自带的 {name} 一样，所以跑出的写寄存器轨迹可以直接用，"
                             f"但 MARS 导出的机器码不是本题编码，喂给 CPU 的机器码请按本题编码手写（或用 CO Card 的汇编器）。")
        result[key] = entry
        line = f"{key:8s} {name:9s} {info['template']}"
        if args.check:
            try:
                programs, _ = instgen.generate(stage, custom.parse_customs(decl), seed=2026)
            except instgen.GenError:
                programs = []
            # 再加上这道题原评测自己的测试程序（截到结束标记为止）
            codes = official_codes(stage, pid)
            with tempfile.TemporaryDirectory() as tmp:
                shutil.copy(sub / f"{name}.class", tmp)
                res = classcheck.compare(stage, decl, args.java, args.check, tmp, programs, [name], codes)
            bad = [r for r in res if r[1] is False]
            line += f"  核对 {sum(1 for r in res if r[1])} 个一致" + (f"，{len(bad)} 个不一致：{bad[0][0]} {bad[0][2]}" if bad else "")
            if key in CONFLICT:
                line += "（与 MARS 自带同名，MARS 实际跑的是自带指令）"
            elif bad:
                failed.append(f"{key}：{bad[0][2]}")
        print(line, flush=True)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", metavar="MARS_JAR", help="课程 MARS（支持 cl 参数）的 jar，用来核对")
    ap.add_argument("--java", default="java")
    args = ap.parse_args()
    out = classgen.PRE
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    index, failed = {}, []
    for path in sorted((ROOT / "problem_pack").glob("*.py")):
        text = path.read_text(encoding="utf-8-sig")
        meta = _meta(text)
        decl = _strip_meta(text)
        try:
            info = classgen.generate(decl, description=meta.get("title", ""))
        except classgen.Untranslatable as error:
            print(f"跳过 {path.name}：{error}")
            continue
        name = info["name"]
        if name in index:
            failed.append(f"{path.name}：指令名 {name} 和 {index[name]['file']} 重复")
            continue
        data = classgen.compile_java(name, info["java"])
        (out / f"{name}.class").write_bytes(data)
        (out / f"{name}.java").write_text(info["java"], encoding="utf-8")
        index[name] = dict(file=path.name, hash=classgen.text_hash(info["java"]), template=info["template"],
                           encoding=info["encoding"])
        line = f"{path.name:22s} {name:8s} {info['template']}"
        if args.check:
            stage = meta.get("stage", "P6").upper()
            programs, _ = instgen.generate(stage, custom.parse_customs(decl), seed=2026)
            programs += custom.extra_tests(decl)
            with tempfile.TemporaryDirectory() as tmp:
                shutil.copy(out / f"{name}.class", tmp)
                res = classcheck.compare(stage, decl, args.java, args.check, tmp, programs, [name])
            bad = [r for r in res if r[1] is False]
            line += f"  核对 {sum(1 for r in res if r[1])} 个程序一致" + (f"，{len(bad)} 个不一致：{bad[0][0]} {bad[0][2]}" if bad else "")
            if bad:
                failed.append(f"{path.name}：{bad[0][2]}")
        print(line)
    builtin = build_builtin(out, args, failed)
    (out / "builtin.json").write_text(json.dumps(builtin, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "README.txt").write_text(
        "CO Card 根据题目参考语义自动生成的新指令 .class，供课程 MARS 的 Settings → Load Instruction 导入。\n"
        "同名的 .java 是对应的源码。由 tools/build_classes.py 生成，不要手改。\n", encoding="utf-8")
    print(f"共 {len(index)} 个题库包 class，{len(builtin)} 个内置题 class")
    if failed:
        print("失败：\n" + "\n".join(failed))
        sys.exit(1)


if __name__ == "__main__":
    main()
