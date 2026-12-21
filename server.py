"""本机评测网页服务：P3–P7 题库评测、ISE 兼容检查、自定义测试、冒险矩阵。仅用 Python 标准库。"""
import argparse
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import threading
import time
import uuid
from urllib.parse import urlsplit, parse_qs, unquote, quote

ROOT = Path(__file__).resolve().parent
import sys
sys.path.insert(0, str(ROOT))
from core import toolchain, custom, hazard, instgen, userprob, bank, quality, wave as wave_mod, shrink as shrink_mod, endless as endless_mod, diagnose as diag_mod, check as check_mod, isefix, classgen  # noqa: E402

VERSION = "1.3.0"
APP = "CO Card"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULES = {"P0": load("p0_judge", ROOT / "p0" / "judge.py"), "P1": load("p1_judge", ROOT / "p1" / "judge.py"),
           "P2": load("p2_judge", ROOT / "p2" / "judge.py"), "P3": load("p3_judge", ROOT / "p3" / "judge.py"), "P4": load("p4_judge", ROOT / "p4" / "judge.py"),
           "P5": load("p5_judge", ROOT / "p5" / "judge.py"), "P6": load("p6_judge", ROOT / "p6" / "judge.py"),
           "P7": load("p7_judge", ROOT / "p7" / "judge.py")}
CASE_FILES = {"P3": ROOT / "p3" / "cases.json", "P4": ROOT / "p4" / "cases.json", "P5": ROOT / "p5" / "cases.json",
              "P6": ROOT / "p6" / "cases.json", "P7": ROOT / "p7" / "cases.json"}
CATALOG = None
JOBS = {}
LOCK = threading.RLock()
WORKER = threading.Lock()
SUBMISSIONS = ROOT / "submissions"
ACCESS_CODE = os.environ.get("ACCESS_CODE", "").strip()
ALLOW_SOURCE_PATH = os.environ.get("ALLOW_SOURCE_PATH", "1").strip().lower() not in ("0", "false", "no")
STATIC = {"/assets/styles.css": ("styles.css", "text/css; charset=utf-8"),
          "/assets/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/assets/favicon.svg": ("favicon.svg", "image/svg+xml"),
          "/assets/endless.js": ("endless.js", "text/javascript; charset=utf-8"),
          "/assets/endless.css": ("endless.css", "text/css; charset=utf-8"),
          "/assets/theme.css": ("theme.css", "text/css; charset=utf-8"),
          "/assets/ui.js": ("ui.js", "text/javascript; charset=utf-8"),
          "/assets/fonts/jersey-10-latin-400-normal.woff2": ("fonts/jersey-10-latin-400-normal.woff2", "font/woff2"),
          "/assets/fonts/inter-latin-wght-normal.woff2": ("fonts/inter-latin-wght-normal.woff2", "font/woff2"),
          "/assets/fonts/jetbrains-mono-latin-wght-normal.woff2": ("fonts/jetbrains-mono-latin-wght-normal.woff2", "font/woff2")}
HAZARD_POINTS = 24


def hazard_spec(stage):
    stage_set = hazard.STAGE_SET[stage]
    total = len(stage_set["producers"]) * len(stage_set["consumers"]) * 4
    return {
        "id": "HAZARD", "key": f"{stage}-HAZARD", "stage": stage, "name": "冒险矩阵", "kind": "hazard",
        "format": "生产者 × 消费者 × 距离 0–3，全组合",
        "description": (f"系统覆盖 {stage} 基础指令之间的数据冒险：{len(stage_set['producers'])} 种生产者 × "
                        f"{len(stage_set['consumers'])} 种消费者 × 4 种距离，共 {total} 组，分成 {HAZARD_POINTS} 个测试点。"
                        "期望由参考模型生成，可以换随机种子得到另一套。"),
        "rtl": "生产者：" + "、".join(stage_set["producers"]) + "\n消费者：" + "、".join(stage_set["consumers"]),
        "other": "不需要新指令；适合在加指令之前确认基础 CPU 的转发与阻塞。",
        "encoding_bits": None, "original": None, "generated": True,
        "cases": [{"id": f"H{i:02d}", "title": f"冒险矩阵 {i:02d}", "cycles": 0} for i in range(1, HAZARD_POINTS + 1)],
    }


def rtl_parse(req):
    """题面识别：名字、写法、编码、RTL、描述。认不出的留空。"""
    from core import rtl
    st = rtl.parse_statement(req.get("text", ""))
    name = st.get("name") or ""
    syntax, pattern, todo = rtl.syntax_and_pattern(name or "newinstr", st.get("operands"), st.get("encoding") or [],
                                                  rtl.changes_pc(st.get("rtl")))
    if not st.get("encoding"):
        pattern, todo = "", ["encoding"]
    if not st.get("rtl"):                          # 没认出“操作”一节：整段当 RTL（同学自己写的就是这种）
        st["rtl"] = req.get("text", "")
    return dict(name=name, syntax=syntax if name else "", pattern=pattern, todo=todo, stage=st.get("stage"),
                rtl=st["rtl"], description=st.get("description", ""), notes=st.get("notes", ""),
                operands_guessed=st.get("operands_guessed", False))


def rtl_translate(req):
    from core import rtl
    name = re.sub(r"\W", "", (req.get("name") or "").strip()) or "newinstr"
    pattern = (req.get("pattern") or "").strip()
    syntax = (req.get("syntax") or "").strip() or name
    stage = (req.get("stage") or "P5").upper()
    r = rtl.translate(req.get("rtl", ""), stage, name, syntax, pattern or "x" * 32, req.get("description", ""),
                      req.get("answers") or {})
    problems = []
    tok = r"([01x]+|rs|rt|rd|base|shamt|offset16|imm16|target26)"
    if r["ok"]:
        if not re.fullmatch(f"{tok}( {tok})*", pattern):
            problems.append("还没填编码（或编码里有认不出的字段）：在上面“编码”里填，或点“按 RTL 猜写法和编码”")
        elif re.search(r"(^| )x{6}( |$)", pattern):
            problems.append("编码里的 opcode / funct 还是 xxxxxx：题面没给的话，随便选一个不和基础指令冲突的就行（点“按 RTL 猜写法和编码”会自动选一个）")
        else:
            try:
                from core import custom as custom_mod
                custom_mod.parse_customs(r["decl"])
            except Exception as e:
                problems.append(f"生成的出题写法有问题：{e}")
        r["suggest"] = rtl_suggest(name, r["decl"], req.get("rtl", ""))
    r["problems"] = problems
    return r


def rtl_suggest(name, decl, text):
    """按 RTL 用到的字段猜一个常见写法和编码（opcode / funct 选课程 MARS 和基础指令都没用的）。"""
    from core import rtl, tagen
    m = re.search(r"def \w+\(cpu(?:, )?([^)]*)\)", decl)
    used = set(x.strip() for x in (m.group(1) if m else "").split(",") if x.strip())
    branch = rtl.changes_pc(text)
    op = next(o for o in tagen.FREE_OPS[::-1] if o not in tagen._base_codes()[0])
    fn = next(f for f in tagen.FREE_FUNCTS[::-1] if f not in tagen._base_codes()[1])
    if "index" in used:
        return dict(syntax=f"{name} target", pattern=f"{op:06b} target26")
    if "base" in used:
        return dict(syntax=f"{name} rt, offset(base)", pattern=f"{op:06b} base rt offset16")
    if "imm" in used and branch:
        regs = [r for r in ("rs", "rt") if r in used]
        return dict(syntax=f"{name} " + ", ".join(regs + ["label"]),
                    pattern=f"{op:06b} {'rs' if 'rs' in used else '00000'} {'rt' if 'rt' in used else '00000'} offset16")
    if "imm" in used:
        return dict(syntax=f"{name} rt, rs, imm", pattern=f"{op:06b} rs rt imm16")
    regs = [r for r in ("rd", "rs", "rt") if r in used]
    fields = " ".join(r if r in used else "00000" for r in ("rs", "rt", "rd"))
    sh = "shamt" if "shamt" in used else "00000"
    return dict(syntax=f"{name} " + ", ".join(regs + (["shamt"] if "shamt" in used else [])),
                pattern=f"000000 {fields} {sh} {fn:06b}")


def ta_generate(req):
    """助教出题：按阶段 / 类型 / 难度 / 考点生成候选题。"""
    from core import tagen
    stage = req.get("stage", "P5")
    cat = manifest()
    names = [v.get("name") for v in cat.values() if v.get("name") and v.get("stage") in ("P4", "P5", "P6", "P7")]
    pats = [v.get("encoding_bits") for v in cat.values() if v.get("stage") == stage and v.get("encoding_bits")]
    names += list(req.get("avoid") or [])
    pats += list(req.get("avoid_patterns") or [])
    probs = tagen.generate(stage, req.get("types") or [], count=max(1, min(6, int(req.get("count") or 3))),
                           level=int(req.get("level") or 2), points=req.get("points") or (), seed=req.get("seed"),
                           existing_names=names, existing_patterns=pats, opts=req.get("opts"))
    # 语义和题库里已有的题一样：自动换一道（最多 3 次）；微调时（指定了旋钮）只提示不换
    for i, p in enumerate(probs):
        p.twins = _ta_twins(p)
        tries = 0
        while p.twins and not req.get("opts") and tries < 3:
            tries += 1
            alt = tagen.generate(stage, [p.type], count=1, level=int(req.get("level") or 2), points=req.get("points") or (),
                                 existing_names=names + [q.name for q in probs], existing_patterns=pats)
            if not alt:
                break
            alt[0].twins = _ta_twins(alt[0])
            p = probs[i] = alt[0]
    return dict(problems=_ta_dicts(probs))


def _ta_existing(stage):
    cat = manifest()
    names = [v.get("name") for v in cat.values() if v.get("name") and v.get("stage") in ("P4", "P5", "P6", "P7")]
    pats = [v.get("encoding_bits") for v in cat.values() if v.get("stage") == stage and v.get("encoding_bits")]
    return names, pats


_TA_CORPUS = {}


def _ta_corpus(stage):
    """同一阶段题库里所有能拿到出题写法的题：内置题（problem_pack/builtin）+ 题库包 + 我的题库。"""
    from pathlib import Path
    out = []
    for f in sorted(Path(ROOT, "problem_pack", "builtin", stage).glob("*.py")):
        name = re.search(r'@instr\("(\w+)', f.read_text(encoding="utf-8"))
        out.append((f"{stage}-{f.stem}", name.group(1) if name else f.stem, f.read_text(encoding="utf-8")))
    for key, spec in userprob.load_all().items():
        if spec.get("stage") != stage or spec.get("broken"):
            continue
        try:
            out.append((key, spec.get("name", key), bank._decl_only(Path(userprob.file_of(spec)).read_text(encoding="utf-8"))))
        except Exception:
            continue
    return out


def _ta_twins(p):
    from core import tagen
    try:
        return tagen.semantic_twins(p, _ta_corpus(p.stage))
    except Exception:
        return []


def _ta_dicts(probs):
    from core import tagen
    out = []
    for p in probs:
        if not hasattr(p, "twins"):
            p.twins = _ta_twins(p)
        p.examples = tagen.examples(p)
        d = p.to_dict()
        d["statement"] = tagen.statement_md(p)
        out.append(d)
    return out


def ta_set(req):
    """一套考题。"""
    from core import tagen
    stage = req.get("stage", "P5")
    names, pats = _ta_existing(stage)
    probs = tagen.generate_set(stage, req.get("mix", "ramp"), bool(req.get("with_mdu")), req.get("seed"), names, pats)
    for i, p in enumerate(probs):                  # 和题库里已有的题语义相同：单独换掉这一道
        p.twins = _ta_twins(p)
        for _ in range(3):
            if not p.twins:
                break
            others = [q for j, q in enumerate(probs) if j != i]
            alt = tagen.generate(stage, [p.type], count=1, level=p.level, existing_names=names + [q.name for q in others],
                                 existing_patterns=pats + [q.pattern for q in others])
            if not alt:
                break
            alt[0].twins = _ta_twins(alt[0])
            p = probs[i] = alt[0]
    return dict(problems=_ta_dicts(probs))


def _ta_problem(d):
    from core import tagen
    keep = {k: v for k, v in d.items() if k not in ("statement",)}
    return tagen.Problem(**keep)


def ta_export(req):
    """整套导出：学生版 / 助教版 Word、每题 Markdown 题面、.class（或 Java 源码）、测试程序和标准输出。返回 zip 字节。"""
    import io
    import zipfile
    from core import tagen, custom as custom_mod, instgen
    from core.asm import layout
    from core.isa_sim import Machine
    probs = [_ta_problem(d) for d in req.get("problems") or []]
    if not probs:
        raise ValueError("没有题目可以导出")
    stage = probs[0].stage
    title = (req.get("title") or f"{stage} 上机模拟题").strip()
    buf = io.BytesIO()
    javac = classgen.find_javac()
    lines = [f"{title}", "", "目录说明：",
             "  学生版题面.docx / 助教版题面.docx  整套题面（助教版附实现要点和判题语义）",
             "  题面/                每道题的 Markdown 题面（学生版）",
             "  class/               课程 MARS 用的 .class：和 Mars.jar 放在同一个文件夹，Settings → Load Instruction 导入",
             "  测试/<指令>/          CO Card 自动生成的测试程序：NN.asm 汇编、NN.hex 机器码（每行一个字）、NN.out 标准输出",
             "  出题写法/            判题语义，可以在 CO Card 出题页打开或存进题库", ""]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("学生版题面.docx", tagen.set_docx(probs, title, teacher=False))
        z.writestr("助教版题面.docx", tagen.set_docx(probs, title, teacher=True))
        for i, p in enumerate(probs, 1):
            impl = p.impl
            p.impl = []
            z.writestr(f"题面/{i}_{p.name}.md", tagen.statement_md(p))
            p.impl = impl
            z.writestr(f"出题写法/{stage}_{p.name}.py", p.decl)
            info = classgen.generate(p.decl, description=p.title)
            if javac:
                try:
                    z.writestr(f"class/{info['name']}.class", classgen.compile_java(info["name"], info["java"], javac))
                except Exception as e:
                    lines.append(f"{p.name}.class 编译失败：{e}")
                    z.writestr(f"class/{info['name']}.java", info["java"])
            else:
                z.writestr(f"class/{info['name']}.java", info["java"])
            customs = custom_mod.parse_customs(p.decl)
            programs, _ = instgen.generate(stage, customs, seed=2026)
            for k, (t, asm_text) in enumerate(programs, 1):
                code, _, _ = custom_mod.program_from_asm(stage, asm_text, customs)
                hexlines, finish = layout(code)                 # 末尾补结束标记，和判题时给 CPU 的 code.txt 一样
                m = Machine(stage, code, customs, max_steps=200000)
                m.run(finish)
                z.writestr(f"测试/{p.name}/{k:02d}.asm", f"# {t}\n" + asm_text)
                z.writestr(f"测试/{p.name}/{k:02d}.hex", "\n".join(hexlines) + "\n")
                z.writestr(f"测试/{p.name}/{k:02d}.out", "\n".join(l for _, l in m.seq) + "\n")
        if not javac:
            lines.append("这台电脑没有找到 JDK，class/ 里放的是 Java 源码；装好 JDK 后在 CO Card 里点“下载 .class”即可得到编译好的文件。")
        z.writestr("说明.txt", "\n".join(lines) + "\n")
    return buf.getvalue(), title


def ta_save(req):
    """把一组题存进题库（默认模拟题）。编码和已有题冲突时自动换一个空位；每题先跑质量分析，把补充测试一起存。"""
    from core import quality
    group = req.get("group") or "mock"
    out = []
    for d in req.get("problems") or []:
        p = _ta_problem(d)
        decl, pattern = p.decl, p.pattern
        errors, _ = bank.check(p.stage, group, bank.next_id(p.stage, group) if group != "mine" else "", pattern)
        moved = None
        if any("编码" in e for e in errors):
            v = bank.free_slot(p.stage, pattern)
            if v is not None:
                toks = pattern.split()
                if toks[0] == "000000":
                    toks[-1] = f"{v:06b}"
                else:
                    toks[0] = f"{v:06b}"
                new = " ".join(toks)
                decl = decl.replace(f'"{pattern}"', f'"{new}"')
                moved = f"编码和题库里已有的题冲突，已换成 {new}"
                pattern = new
        rep = quality.analyze(p.stage, decl)
        exs = getattr(p, "examples", None) or []
        desc = p.description
        note = "操作（RTL）：\n" + p.rtl + ("\n" + "\n".join(p.funcs) if p.funcs else "") + ("\n" + p.note if p.note else "")
        if exs:
            note += "\n\n示例：\n" + "\n".join(f"{k}. 执行前 {e['given']}；{e['asm']}（位于 {e['pc']}）→ {e['result']}" for k, e in enumerate(exs, 1))
        if p.impl:
            note += "\n\n助教备注（实现要点）：\n" + "\n".join(f"· {h}：{t}" for h, t in p.impl)
        pid = bank.next_id(p.stage, group) if group != "mine" else ""
        r = bank.save(p.stage, group, decl, title=p.title, description=desc, source="助教出题（CO Card 自动生成）",
                      note=note, pid=pid, auto_tests=rep["added"])
        out.append(dict(name=p.name, key=r["key"], id=pid, moved=moved))
    return dict(saved=out)


def ta_check(req):
    from core import tagen
    p = tagen.Problem(**{k: req[k] for k in ("stage", "name", "syntax", "pattern", "decl", "rtl")})
    r = tagen.check(p, seed=int(req.get("seed") or 2026))
    q = r.get("quality") or {}
    return dict(ok=r["ok"], problems=r.get("problems", []), rtl=r.get("rtl"), points=r.get("points"),
                coverage=q.get("coverage"), mutation=q.get("mutation"), added=q.get("added", []),
                mars=q.get("mars", []), probe=q.get("probe", []))


def manifest():
    return {**base_manifest(), **userprob.load_all()}


def base_manifest():
    global CATALOG
    if CATALOG is None:
        merged = {}
        for stage, path in CASE_FILES.items():
            for key, spec in json.loads(path.read_text(encoding="utf-8")).items():
                merged[f"{stage}-{key}"] = {**spec, "stage": stage, "key": f"{stage}-{key}"}
            if stage in hazard.STAGE_SET:
                merged[f"{stage}-HAZARD"] = hazard_spec(stage)
        pre = {}
        for stage in ("P0", "P1", "P2"):
            for key, spec in MODULES[stage].manifest().items():
                pre[f"{stage}-{key}"] = {**spec, "key": f"{stage}-{key}"}
        for key in classgen.builtin_index():
            if key in merged:
                merged[key]["has_class"] = True
        for key in ("P4-MIXED", "P4-Q11"):
            if key in merged:
                merged[key]["has_class"] = True
        CATALOG = {**pre, **merged}
    return CATALOG


def normalize(key):
    key = str(key or "").upper()
    return key if "-" in key else "P6-" + key


def snapshot(job):
    return {k: v for k, v in job.items() if not k.startswith("_")}


def save_meta(job):
    try:
        folder = SUBMISSIONS / job["id"]
        folder.mkdir(parents=True, exist_ok=True)
        summary = job.get("summary") or {}
        results = [{k: r.get(k) for k in ("id", "title", "status", "message", "cycles", "budget") if k in r}
                   for r in (summary.get("results") or [])]
        data = {k: job.get(k) for k in ("id", "kind", "problem", "stage", "raw", "encoding", "backend", "state", "message",
                                         "created", "source_path", "source", "seed", "user")}
        data["files"] = job.get("files_meta", [])
        if summary:
            data["summary"] = {k: summary.get(k) for k in ("passed", "total", "seconds", "record", "backend")}
            data["results"] = results
        (folder / "meta.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass


def run_job(job, source):
    with WORKER:
        with LOCK:
            job["state"] = "running"
            job["message"] = "正在编译"

        def update(item):
            with LOCK:
                job["results"].append(item)
                job["message"] = f"正在仿真：已完成 {len(job['results'])} 个测试点"
        try:
            stage = job["stage"]
            if job["kind"] == "custom":
                programs = job["_programs"]
                report = None
                if job.get("_generate"):
                    with LOCK:
                        job["message"] = "正在为新指令生成测试点"
                    cs = custom.parse_customs(job.get("_customs", ""))
                    gen, report = instgen.generate(stage, cs, job["_generate"].get("name"), int(job["_generate"].get("seed") or 2026))
                    programs = [dict(name=n, asm=a) for n, a in gen]
                result = custom.run(stage, source, programs, job.get("_customs", ""), backend=job["backend"],
                                    on_result=update)
                if report:
                    result["generated"] = report
            elif job.get("user"):
                with LOCK:
                    job["message"] = "正在生成测试点"
                spec = manifest()[job["problem"]]
                cases, report = userprob.cases_for(spec, int(job.get("seed") or 2026))
                result = MODULES[stage].judge(spec["id"], source, cases=cases, backend=job["backend"],
                                              on_result=update, label=spec["id"])
                result["generated"] = report
            elif job["raw"] == "HAZARD":
                with LOCK:
                    job["message"] = "正在生成冒险矩阵测试"
                programs, _ = hazard.generate(stage, seed=int(job.get("seed") or 2026), points=HAZARD_POINTS)
                cases, infos, folder = custom.prepare(stage, [dict(name=n, asm=a) for n, a in programs])
                for case, info in zip(cases, infos):
                    case["id"] = "H" + case["id"][1:]
                result = MODULES[stage].judge("HAZARD", source, cases=cases, backend=job["backend"],
                                              on_result=update, label="冒险矩阵")
                result["custom"] = [{k: v for k, v in info.items() if k != "expected"} for info in infos]
            elif stage in ("P0", "P1", "P2"):
                result = MODULES[stage].judge(job["raw"], source, on_result=update)
            elif stage == "P3":
                result = MODULES["P3"].judge(job["raw"], source, on_result=update)
                with LOCK:
                    job["results"] = result["results"]
            else:
                result = MODULES[stage].judge(job["raw"], source, job["encoding"], on_result=update, backend=job["backend"])
            with LOCK:
                job.update(state="done", message="评测完成", summary=result)
        except Exception as error:
            with LOCK:
                job.update(state="error", message=str(error))
        save_meta(job)


def receive_source(request, job_dir, stage):
    """把上传的文件写入 job_dir，返回 (source_path, uploaded_meta)。"""
    uploaded = []
    if request.get("source_path"):
        if not ALLOW_SOURCE_PATH:
            raise ValueError("公网部署不允许填写本机路径，请上传文件")
        source = Path(str(request["source_path"]).strip().strip('"')).expanduser().resolve()
        if not source.exists():
            raise ValueError("源码路径不存在：" + str(source))
        if stage == "P3" and (not source.is_file() or source.suffix.lower() != ".circ"):
            raise ValueError("P3 需要 .circ 文件")
        if stage == "P2" and not source.is_file():
            raise ValueError("P2 请填写 .asm 文件的路径")
        if stage == "P0" and (not source.is_file() or source.suffix.lower() != ".circ"):
            raise ValueError("P0 需要 .circ 文件")
        return source, uploaded
    upload = request.get("files", [])
    if stage in ("P0", "P2", "P3"):
        if len(upload) != 1:
            raise ValueError("P2 只提交一个 .asm 文件" if stage == "P2" else stage + " 只提交一个 .circ 文件")
    elif not 1 <= len(upload) <= 200:
        raise ValueError("请选择一个 ZIP，或工程里的 .v / .vh 文件（最多 200 个）")
    total, seen = 0, set()
    for item in upload:
        name = str(item["name"]).replace("\\", "/")
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts or ":" in name:
            raise ValueError("文件名非法：" + name)
        allowed = (".circ",) if stage in ("P0", "P3") else (".asm", ".s", ".txt", "") if stage == "P2" else (".zip", ".v", ".vh")
        if relative.suffix.lower() not in allowed:
            raise ValueError(f"{relative.name}：只接收 " + "、".join(allowed))
        if name.lower() in seen:
            raise ValueError("同名文件重复：" + name)
        seen.add(name.lower())
        content = base64.b64decode(item["data"], validate=True)
        total += len(content)
        if total > 20 * 1024 * 1024:
            raise ValueError("源码总大小超过 20MB")
        target = job_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        uploaded.append({"name": relative.as_posix(), "size": len(content)})
    if stage in ("P0", "P2", "P3"):
        return job_dir / Path(uploaded[0]["name"]), uploaded
    zips = list(job_dir.rglob("*.zip"))
    if zips and (len(zips) != 1 or len(upload) != 1):
        raise ValueError("ZIP 必须单独上传")
    return (zips[0] if zips else job_dir), uploaded


def job_info(job_id):
    with LOCK:
        if job_id in JOBS:
            return dict(JOBS[job_id])
    meta = SUBMISSIONS / job_id / "meta.json"
    if re.fullmatch(r"[a-f0-9]{32}", job_id) and meta.is_file():
        return json.loads(meta.read_text(encoding="utf-8"))
    raise ValueError("找不到这次提交")


def rebuild_case(job, case_id):
    """按提交记录重新构造某个测试点（code.txt、plusargs、清单）。"""
    stage = job["stage"]
    if stage == "P3":
        raise ValueError("P3 是 Logisim 电路，不支持波形查看")
    if job.get("kind") == "custom":
        saved = SUBMISSIONS / job["id"] / "custom_tests.json"
        data = json.loads(saved.read_text(encoding="utf-8")) if saved.is_file() else {
            "programs": job.get("_programs"), "customs": job.get("_customs", ""), "generate": job.get("_generate")}
        programs = data.get("programs") or []
        if data.get("generate"):
            cs = custom.parse_customs(data.get("customs", ""))
            gen, _ = instgen.generate(stage, cs, data["generate"].get("name"), int(data["generate"].get("seed") or 2026))
            programs = [dict(name=n, asm=a) for n, a in gen]
        cases, _, _ = custom.prepare(stage, programs, data.get("customs", ""))
    else:
        spec = manifest().get(job["problem"])
        if not spec:
            raise ValueError("题目不存在")
        if spec["id"] == "HAZARD":
            programs, _ = hazard.generate(stage, seed=int(job.get("seed") or 2026), points=HAZARD_POINTS)
            cases, _, _ = custom.prepare(stage, [dict(name=n, asm=a) for n, a in programs])
            for case in cases:
                case["id"] = "H" + case["id"][1:]
        elif spec.get("kind") == "user":
            cases, _ = userprob.cases_for(spec, int(job.get("seed") or 2026))
        elif stage == "P7":
            cases = MODULES["P7"].load_cases(spec, [case_id])
        else:
            cases = MODULES[stage].load_cases(spec, job.get("encoding") or "practice", [case_id])
    case = next((c for c in cases if c["id"] == case_id), None)
    if case is None:
        raise ValueError("测试点不存在")
    return case


SHRINKS = {}


def shrink_setup(job, case_id):
    """为某次提交的某个测试点准备：测试点、参考模型、判定函数、结束标记地址、可导出的新指令声明。"""
    stage = job["stage"]
    case = rebuild_case(job, case_id)
    customs = None
    if job.get("kind") == "custom":
        saved = SUBMISSIONS / job["id"] / "custom_tests.json"
        data = json.loads(saved.read_text(encoding="utf-8")) if saved.is_file() else {"customs": job.get("_customs", "")}
        customs = data.get("customs", "") or ""
    else:
        spec = manifest()[job["problem"]]
        if spec["id"] == "HAZARD":
            customs = ""
        elif spec.get("kind") == "user":
            customs = userprob._strip_meta(userprob.file_of(spec).read_text(encoding="utf-8-sig"))
    if customs is not None:
        finish = case.get("finish_pc")
        if isinstance(finish, str):
            finish = int(finish, 16)
        golden = shrink_mod.golden_isa(stage, customs, finish, shrink_mod.irqs_of(case))
    else:
        spec = manifest()[job["problem"]]
        raw = next((c for c in spec["cases"] if c["id"] == case_id), {})
        finish = raw.get("finish_pc")
        if isinstance(finish, str):
            finish = int(finish, 16)
        golden = shrink_mod.golden_builtin(stage, spec["id"], case.get("spec") or raw, (job.get("encoding") == "original"))
    if stage == "P7":
        spec7 = case.get("spec") or {}
        evaluate = lambda exp, out, rc, to: (dict(status="TLE", message="评测超时（墙钟）") if to
                                             else MODULES["P7"].evaluate(spec7, exp, out, rc))
    else:
        evaluate = lambda exp, out, rc, to: MODULES[stage].evaluate(exp, out, rc, to)
    return case, golden, evaluate, finish, customs


def run_shrink(item, job, case_id):
    try:
        case, golden, evaluate, finish, customs = shrink_setup(job, case_id)
    except Exception as error:
        with LOCK:
            item.update(state="error", message=str(error))
        return
    source = job.get("source") or job.get("source_path")
    shrink_core(item, job["stage"], source, case, golden, evaluate, finish, customs)


def start_shrink(stage, source, case, golden, evaluate, finish, customs, **extra):
    """供无尽模式等调用：直接给出测试点与参考模型，返回 SHRINKS 里的条目。"""
    sid = uuid.uuid4().hex[:12]
    item = dict(id=sid, state="running", tests=0, remaining=None, original=None, stage=stage, **extra)
    item["_source"] = source
    with LOCK:
        SHRINKS[sid] = item
    threading.Thread(target=shrink_core, args=(item, stage, source, case, golden, evaluate, finish, customs),
                     daemon=True).start()
    return item


def shrink_core(item, stage, source, case, golden, evaluate, finish, customs):
    def progress(**kw):
        with LOCK:
            item.update(kw)
    item["stage"] = stage
    item["_source"] = source
    try:
        listing = diag_mod.load_listing(case.get("listing"))
        tb, top = wave_mod.TB[stage]
        tb_factory = getattr(MODULES["P4"], "tb_factory", None) if stage == "P4" else None
        s = shrink_mod.Shrinker(stage, source, case, golden, evaluate, listing, finish, tb, top, progress, tb_factory)
        item["_shrinker"] = s
        out = s.run()
        folder = ROOT / "runs" / "shrink" / item["id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "code.txt").write_text("".join(f"{w:08x}\n" for w in out["words"]), encoding="ascii")
        kept = [(0x3000 + 4 * i, w) for i, w in enumerate(out["words"]) if w]
        lst = "\n".join(f"{pc:08x}  {w:08x}  {listing.get(pc, '')}" for pc, w in kept) + "\n"
        (folder / "program.lst").write_text(lst, encoding="utf-8")
        result = dict(out["result"])
        exp = out["expected"]
        lines = exp if isinstance(exp, list) else [f'@{e["pc"]}: ${e["reg"]} <= {e["value"]}' for e in exp.get("grf", [])]
        if result.get("status") != "AC":
            diag_mod.enrich(stage, result, {"expected_lines": lines}, out["output"], listing)
        shrunk_case = dict(case, code=folder / "code.txt", listing=folder / "program.lst")
        program = [dict(pc=f"{pc:08x}", word=f"{w:08x}", asm=listing.get(pc, custom.disassemble(w)),
                        marker=finish is not None and finish <= pc <= finish + 8) for pc, w in kept]
        effective = sum(1 for p in program if not p["marker"])
        export = None
        if customs is not None:
            body = ["# 自动缩短得到的最小程序（地址与原测试点一致，nop 已省略为 .word 0）", ".text"]
            in_k = False
            for i, w in enumerate(out["words"]):
                pc = 0x3000 + 4 * i
                if finish is not None and finish <= pc < 0x4180:
                    continue
                if pc >= 0x4180 and not in_k:
                    body.append(".ktext 0x4180")
                    in_k = True
                if pc < 0x4180 or in_k:
                    body.append(f"    .word 0x{w:08x}    # {listing.get(pc, '') if w else 'nop'}")
            export = dict(asm="\n".join(body) + "\n", customs=customs)
        with LOCK:
            item.update(state="done", result=result, program=program, export=export, tests=out["tests"],
                        seconds=out["seconds"], original=out["original_count"], remaining=effective,
                        timed_out=out["timed_out"], code="".join(f"{w:08x}\n" for w in out["words"]),
                        _case=shrunk_case)
    except Exception as error:
        with LOCK:
            item.update(state="error", message=str(error))


ENDLESS = {}


def endless_shrink(session, key, n=None):
    """为无尽模式里的某个 bug 启动缩短，返回 SHRINKS 条目。"""
    bug, n, saved = session.bug_case(key, n)
    if bug.get("shrink") and n == min(bug["rounds"]):
        with LOCK:
            item = SHRINKS.get(bug["shrink"])
        if item and item.get("state") != "error":
            return item
    case = saved["case"]
    stage = session.stage
    golden = shrink_mod.golden_isa(stage, saved["customs"], case["finish_pc"], shrink_mod.irqs_of(case))
    if stage == "P7":
        spec7 = case["spec"]
        evaluate = lambda exp, out, rc, to: (dict(status="TLE", message="评测超时（墙钟）") if to
                                             else MODULES["P7"].evaluate(spec7, exp, out, rc))
    else:
        evaluate = lambda exp, out, rc, to: MODULES[stage].evaluate(exp, out, rc, to)
    item = start_shrink(stage, session.source, case, golden, evaluate, case["finish_pc"], saved["customs"],
                        endless=session.id, bug=key, round=n)
    with session.lock:
        bug["shrink"] = item["id"]
    return item


def start_endless(request):
    stage = str(request.get("stage", "P6")).upper()
    if stage not in ("P4", "P5", "P6", "P7"):
        raise ValueError("无尽模式支持 P4–P7")
    sid = uuid.uuid4().hex[:12]
    job_dir = SUBMISSIONS / ("endless_" + sid)
    job_dir.mkdir(parents=True)
    source, _ = receive_source(request, job_dir, stage)
    instr = []
    users = userprob.load_all()
    for key in request.get("instr_keys") or []:
        spec = users.get(key)
        if spec and spec["stage"] == stage:
            text = userprob._strip_meta(userprob.file_of(spec).read_text(encoding="utf-8-sig"))
            instr.append(dict(key=key, title=spec.get("title", key), customs=text))
    extra = str(request.get("customs") or "").strip()
    if extra and ALLOW_SOURCE_PATH:
        custom.parse_customs(extra)           # 先检查能否解析，出错直接报给网页
        instr.append(dict(key="GEN", title="新指令页的声明", customs=extra))
    session = endless_mod.Session(sid, stage, source, mode=request.get("mode", "endurance"),
                                  target=request.get("target", 1000), minutes=request.get("minutes", 10),
                                  pools=request.get("pools") or ["random"], level=request.get("level", "normal"),
                                  seed=request.get("seed"), instr=instr,
                                  folder=toolchain.ascii_work_root() / "endless" / sid)
    if session.mode == "challenge":
        session.on_finish = lambda s: s.bugs and endless_shrink(s, s.first_bug)
    with LOCK:
        ENDLESS[sid] = session
    threading.Thread(target=session.run, daemon=True).start()
    return session


def start_job(job, source):
    with LOCK:
        JOBS[job["id"]] = job
    save_meta(job)
    threading.Thread(target=run_job, args=(job, source), daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def allowed(self):
        if not ACCESS_CODE:
            return True
        if self.headers.get("X-Access-Code", "") == ACCESS_CODE:
            return True
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == "judge_code" and unquote(value) == ACCESS_CODE:
                return True
        return False

    def send(self, status, body, content_type="application/json; charset=utf-8", headers=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def send_builtin_class(self, key, kind):
        """内置题：发布时已编译好的 class（problem_pack/classes/builtin）。"""
        key = normalize(key)
        if key == "P4-MIXED":
            return self.send(200 if kind == "info" else 404, {"ok": False, "error": "这组是 SPE、CABC、LHBOC 三条指令的综合测试，没有单独的新指令；三个 .class 分别到 P4-SPE、P4-CABC、P4-LHBOC 题下载，一起导入 MARS 即可。"})
        if key == "P4-Q11":
            return self.send(200 if kind == "info" else 404, {"ok": False, "error": "MARS 本身就有 xor，编码和本题完全相同，直接写就行，不需要 .class。"})
        entry = classgen.builtin_index().get(key)
        if not entry:
            return self.send(200 if kind == "info" else 404, {"ok": False, "error": "这道题没有对应的新指令 .class"})
        folder = classgen.PRE / "builtin" / key
        if kind == "java":
            return self.send(200, (folder / f"{entry['name']}.java").read_bytes(), "text/x-java-source; charset=utf-8",
                             {"Content-Disposition": f'attachment; filename="{entry["name"]}.java"'})
        if kind == "class":
            return self.send(200, (folder / f"{entry['name']}.class").read_bytes(), "application/java-vm",
                             {"Content-Disposition": f'attachment; filename="{entry["name"]}.class"'})
        return self.send(200, {"ok": True, "name": entry["name"], "template": entry["template"], "encoding": entry["encoding"],
                               "format": entry["format"], "warn": entry.get("warn", ""), "javac": bool(classgen.find_javac()),
                               "precompiled": True,
                               "usage": classgen.USAGE.format(name=entry["name"], template=entry["template"])})

    def send_class(self, decl, description, kind, name=None):
        """kind：info（JSON：示例写法、编码、能否生成）/ java（源码）/ class（编译好的文件）。"""
        try:
            if kind == "java":
                info = classgen.generate(decl, custom_name=name, description=description)
                return self.send(200, info["java"].encode("utf-8"), "text/x-java-source; charset=utf-8",
                                 {"Content-Disposition": f'attachment; filename="{info["name"]}.java"'})
            if kind == "class":
                info = classgen.build(decl, description=description, custom_name=name)
                return self.send(200, info["class_bytes"], "application/java-vm",
                                 {"Content-Disposition": f'attachment; filename="{info["name"]}.class"'})
            info = classgen.generate(decl, custom_name=name, description=description)
            return self.send(200, {"ok": True, "name": info["name"], "template": info["template"],
                                   "encoding": info["encoding"], "format": info["format"],
                                   "usage": classgen.USAGE.format(name=info["name"], template=info["template"]),
                                   "javac": bool(classgen.find_javac()),
                                   "precompiled": classgen.is_precompiled(info),
                                   "warn": classgen.mars_clash(info["name"])})
        except classgen.Untranslatable as error:
            return self.send(200 if kind == "info" else 400, {"ok": False, "error": "这道题的语义里有翻译器还不支持的写法：" + str(error)})
        except ValueError as error:
            return self.send(400, {"ok": False, "error": str(error)})

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        if path.startswith("/api/") and not self.allowed():
            return self.send(401, {"error": "需要访问码"})
        if path == "/":
            return self.send(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path in STATIC:
            name, kind = STATIC[path]
            return self.send(200, (ROOT / "assets" / name).read_bytes(), kind)
        if path == "/api/problems":
            return self.send(200, manifest())
        if path == "/api/bank/next":
            q = parse_qs(url.query)
            stage = q.get("stage", ["P6"])[0].upper()
            key = q.get("key", [""])[0]
            spec = userprob.load_all().get(key)
            return self.send(200, {"id": bank.next_id(stage, q.get("group", ["past"])[0], userprob.file_of(spec) if spec else None)})
        if path == "/api/bank/source":
            return self.send(200, bank.source(parse_qs(url.query).get("key", [""])[0]))
        if path == "/api/class":
            q = parse_qs(url.query)
            spec = userprob.load_all().get(q.get("problem", [""])[0])
            if not spec or spec.get("kind") != "user":
                return self.send_builtin_class(q.get("problem", [""])[0], q.get("kind", ["info"])[0])
            text = userprob.file_of(spec).read_text(encoding="utf-8-sig", errors="replace")
            return self.send_class(userprob._strip_meta(text), spec.get("title") or spec.get("description", ""),
                                   q.get("kind", ["info"])[0])
        if path == "/api/isefix/status":
            return self.send(200, isefix.status())
        if path == "/api/status":
            return self.send(200, {**toolchain.status(), "version": VERSION, "app": APP})
        if path == "/api/custom/template":
            return self.send(200, {"customs": custom.TEMPLATE, "asm": custom.SAMPLE_ASM})
        if path == "/api/submissions":
            items = []
            for meta in sorted(SUBMISSIONS.glob("*/meta.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:200]:
                try:
                    items.append(json.loads(meta.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    pass
            return self.send(200, items)
        if path.startswith("/api/submissions/") and "/file/" in path:
            rest = path[len("/api/submissions/"):]
            job_id, _, name = rest.partition("/file/")
            if not re.fullmatch(r"[a-f0-9]{32}", job_id):
                return self.send(404, {"error": "记录不存在"})
            name = unquote(name)
            relative = Path(name)
            if not name or relative.name == "meta.json" or relative.is_absolute() or ".." in relative.parts or ":" in name:
                return self.send(400, {"error": "文件名非法"})
            base = (SUBMISSIONS / job_id).resolve()
            target = (base / relative).resolve()
            if base != target and base not in target.parents:
                return self.send(400, {"error": "文件名非法"})
            if not target.is_file():
                return self.send(404, {"error": "文件不存在"})
            disposition = f"attachment; filename*=UTF-8''{quote(relative.name)}"
            return self.send(200, target.read_bytes(), "application/octet-stream", {"Content-Disposition": disposition})
        if path == "/api/endless":
            with LOCK:
                items = list(ENDLESS.values())
            data = []
            for x in sorted(items, key=lambda x: -x.started):
                snap = x.snapshot()
                data.append({k: snap[k] for k in ("id", "stage", "mode", "state", "played", "failed", "target",
                                                  "elapsed", "started", "reason", "level_name")})
            return self.send(200, data)
        if path.startswith("/api/endless/"):
            key = path.rsplit("/", 1)[-1]
            with LOCK:
                sess = ENDLESS.get(key)
            if not sess:
                return self.send(404, {"error": "这一局已经不在了（评测机重启过），请重新开始"})
            return self.send(200, sess.snapshot())
        if path.startswith("/api/shrink/"):
            key = path.rsplit("/", 1)[-1]
            with LOCK:
                item = SHRINKS.get(key)
                data = {k: v for k, v in item.items() if not k.startswith("_")} if item else None
            return self.send(200 if data else 404, data or {"error": "记录不存在"})
        if path.startswith("/api/jobs/"):
            key = path.rsplit("/", 1)[-1]
            with LOCK:
                item = snapshot(JOBS[key]) if key in JOBS else None
            if item is None:
                meta = SUBMISSIONS / key / "meta.json"
                if re.fullmatch(r"[a-f0-9]{32}", key) and meta.is_file():
                    item = json.loads(meta.read_text(encoding="utf-8"))
                    item.setdefault("results", [])
                    item["restored"] = True
            return self.send(200 if item else 404, item or {"error": "记录不存在"})
        if path == "/api/code":
            query = parse_qs(url.query)
            spec = manifest().get(normalize(query.get("problem", [""])[0]))
            case = query.get("case", [""])[0]
            if not spec or spec.get("generated") or case not in {c["id"] for c in spec["cases"]}:
                return self.send(404, {"error": "测试点不存在"})
            if spec["stage"] == "P3":
                return self.send(404, {"error": "P3 不提供测试点机器码"})
            if spec["stage"] in ("P0", "P1", "P2"):
                kind = query.get("kind", ["input"])[0]
                text = MODULES[spec["stage"]].case_text(spec["id"], case, kind)
                return self.send(200, text.encode("utf-8"), "text/plain; charset=utf-8")
            base = ROOT / spec["stage"].lower()
            original = query.get("encoding", ["practice"])[0] == "original" and spec.get("original")
            folder = base / spec["path"] / case
            kind = query.get("kind", ["code"])[0]
            names = {"code": ["code_original.txt" if original else "code.txt"],
                     "asm": ["program.lst", "listing.txt", "program.asm"],
                     "expected": ["expected.log", "expected_grf.log"]}.get(kind, [])
            for name in names:
                if (folder / name).is_file():
                    return self.send(200, (folder / name).read_bytes(), "text/plain; charset=utf-8")
            return self.send(404, {"error": "文件不存在"})
        return self.send(404, {"error": "地址不存在"})

    def read_json(self, limit=30 * 1024 * 1024):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= limit:
            raise ValueError("请求大小须在 30MB 以内")
        return json.loads(self.rfile.read(length))

    def do_POST(self):
        origin = self.headers.get("Origin")
        proto = self.headers.get("X-Forwarded-Proto", "http")
        if origin and origin != (f"{proto}://" + self.headers.get("Host", "")):
            return self.send(403, {"error": "仅接受本站页面的请求"})
        if not self.allowed():
            return self.send(401, {"error": "需要访问码"})
        path = urlsplit(self.path).path
        try:
            request = self.read_json()
            if path == "/api/class":
                return self.send_class(str(request.get("decl", "")), "", str(request.get("kind", "info")),
                                       request.get("name") or None)
            if path.startswith("/api/isefix/"):
                if not ALLOW_SOURCE_PATH:
                    raise ValueError("公网部署不能修改本机的 ISE")
                action = path.rsplit("/", 1)[-1]
                if action == "apply":
                    return self.send(200, isefix.apply())
                if action == "restore":
                    return self.send(200, isefix.restore())
                if action == "elevate":
                    return self.send(200, isefix.elevate(str(request.get("script", ""))))
                if action == "selftest":
                    return self.send(200, isefix.selftest())
                raise ValueError("未知操作")
            if path == "/api/config":
                if not ALLOW_SOURCE_PATH:
                    raise ValueError("公网部署不允许修改设置")
                data = toolchain.save_config(request)
                return self.send(200, {**toolchain.status(), "config": data})
            if path in ("/api/custom/preview", "/api/custom") and not ALLOW_SOURCE_PATH and str(request.get("customs", "")).strip():
                raise ValueError("公网部署不允许新指令声明（它会执行 Python 代码），请在本机运行评测机")
            if path == "/api/shrink":
                job = job_info(str(request.get("job", "")))
                case_id = str(request.get("case", ""))
                if not (job.get("source") or job.get("source_path")):
                    raise ValueError("这次提交没有保存源码位置，请重新提交后再缩短")
                sid = uuid.uuid4().hex[:12]
                item = dict(id=sid, job=job["id"], case=case_id, state="running", tests=0, remaining=None, original=None)
                with LOCK:
                    SHRINKS[sid] = item
                threading.Thread(target=run_shrink, args=(item, job, case_id), daemon=True).start()
                return self.send(202, {"id": sid})
            if path == "/api/endless":
                session = start_endless(request)
                return self.send(202, {"id": session.id})
            if path.startswith("/api/endless/"):
                parts = path.split("/")
                key, action = parts[3], (parts[4] if len(parts) > 4 else "")
                with LOCK:
                    sess = ENDLESS.get(key)
                if not sess:
                    raise ValueError("这一局已经不在了（评测机重启过），请重新开始")
                if action == "control":
                    sess.control(str(request.get("action", "")))
                    return self.send(200, sess.snapshot())
                if action == "shrink":
                    item = endless_shrink(sess, str(request.get("bug", "")), request.get("round"))
                    return self.send(202, {"id": item["id"]})
                if action == "export":
                    bug, n, saved = sess.bug_case(str(request.get("bug", "")), request.get("round"))
                    head = f"# 无尽模式 第 {n} 关（{bug['title']}，种子 {sess.seed * 100000 + n}）\n"
                    return self.send(200, {"asm": head + saved["asm"], "customs": saved["customs"], "round": n})
                raise ValueError("未知操作")
            if path == "/api/wave" and request.get("endless"):
                with LOCK:
                    sess = ENDLESS.get(str(request["endless"]))
                if not sess:
                    raise ValueError("这一局已经不在了")
                bug, n, saved = sess.bug_case(str(request.get("bug", "")), request.get("round"))
                tb_factory = getattr(MODULES["P4"], "tb_factory", None) if sess.stage == "P4" else None
                w, listing = wave_mod.capture(("endless", sess.id, n), sess.stage, sess.source, saved["case"], tb_factory)
                pc = request.get("pc")
                data = wave_mod.window(w, listing, request.get("start"), int(request.get("count") or 40),
                                       request.get("signals"), int(pc, 16) if pc else None, request.get("stages"))
                return self.send(200, data)
            if path == "/api/wave" and request.get("shrink"):
                with LOCK:
                    item = SHRINKS.get(str(request["shrink"]))
                if not item or item.get("state") != "done":
                    raise ValueError("缩短结果不存在或还没完成")
                stage, source = item["stage"], item["_source"]
                tb_factory = getattr(MODULES["P4"], "tb_factory", None) if stage == "P4" else None
                w, listing = wave_mod.capture(("shrink", item["id"]), stage, source, item["_case"], tb_factory)
                pc = request.get("pc")
                data = wave_mod.window(w, listing, request.get("start"), int(request.get("count") or 40),
                                       request.get("signals"), int(pc, 16) if pc else None, request.get("stages"))
                return self.send(200, data)
            if path == "/api/wave":
                job = job_info(str(request.get("job", "")))
                case_id = str(request.get("case", ""))
                source = job.get("source") or job.get("source_path")
                if not source:
                    raise ValueError("这次提交没有保存源码位置，请重新提交后再查看波形")
                case = rebuild_case(job, case_id)
                tb_factory = getattr(MODULES["P4"], "tb_factory", None) if job["stage"] == "P4" else None
                w, listing = wave_mod.capture((job["id"], case_id), job["stage"], source, case, tb_factory)
                pc = request.get("pc")
                data = wave_mod.window(w, listing, request.get("start"), int(request.get("count") or 40),
                                       request.get("signals"), int(pc, 16) if pc else None, request.get("stages"))
                return self.send(200, data)
            if path == "/api/custom/generate":
                if not ALLOW_SOURCE_PATH:
                    raise ValueError("公网部署不允许新指令声明")
                stage = str(request.get("stage", "P6")).upper()
                cs = custom.parse_customs(request.get("customs", ""))
                programs, report = instgen.generate(stage, cs, request.get("name"), int(request.get("seed") or 2026))
                report["names"] = [c.name for c in cs]
                return self.send(200, report)
            if path == "/api/quality":
                if not ALLOW_SOURCE_PATH:
                    raise ValueError("公网部署不允许新指令声明")
                stage = str(request.get("stage", "P6")).upper()
                return self.send(200, quality.analyze(stage, request.get("customs", ""), int(request.get("seed") or 2026)))
            if path == "/api/rtl/parse":
                return self.send(200, rtl_parse(request))
            if path == "/api/rtl/translate":
                return self.send(200, rtl_translate(request))
            if path == "/api/ta/generate":
                return self.send(200, ta_generate(request))
            if path == "/api/ta/check":
                return self.send(200, ta_check(request))
            if path == "/api/ta/set":
                return self.send(200, ta_set(request))
            if path == "/api/ta/save":
                if not ALLOW_SOURCE_PATH:
                    raise ValueError("公网部署不允许保存题目")
                return self.send(200, ta_save(request))
            if path == "/api/ta/export":
                data, title = ta_export(request)
                from urllib.parse import quote
                return self.send(200, data, "application/zip",
                                 {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(title)}.zip"})
            if path == "/api/bank/save":
                if not ALLOW_SOURCE_PATH:
                    raise ValueError("公网部署不允许保存题目")
                r = bank.save(str(request.get("stage", "P6")).upper(), request.get("group", ""), request.get("customs", ""),
                              title=request.get("title", ""), description=request.get("description", ""),
                              source=request.get("source", ""), note=request.get("note", ""), pid=request.get("id", ""),
                              auto_tests=request.get("auto_tests") or [], replace=request.get("replace") or None)
                return self.send(200, r)
            if path == "/api/bank/delete":
                if not ALLOW_SOURCE_PATH:
                    raise ValueError("公网部署不允许删除题目")
                return self.send(200, bank.delete(request.get("key", "")))
            if path == "/api/user_problems":
                if not ALLOW_SOURCE_PATH:
                    raise ValueError("公网部署不允许保存题目")
                stage = str(request.get("stage", "P6")).upper()
                name = userprob.save(stage, request.get("title", ""), request.get("description", ""), request.get("customs", ""))
                key = next((k for k, v in userprob.load_all().items() if v.get("file") == name), None)
                return self.send(200, {"file": name, "key": key})
            if path == "/api/custom/preview":
                stage = str(request.get("stage", "P6")).upper()
                cases, infos, folder = custom.prepare(stage, request.get("programs", []), request.get("customs", ""))
                return self.send(200, {"programs": infos})
            if path == "/api/lint":
                stage = str(request.get("stage", "P6")).upper()
                job_dir = SUBMISSIONS / ("lint_" + uuid.uuid4().hex)
                job_dir.mkdir(parents=True)
                source, _ = receive_source(request, job_dir, stage)
                try:
                    report = check_mod.check(stage, source, use_ise=bool(request.get("use_ise", True)))
                finally:
                    import shutil
                    shutil.rmtree(job_dir, ignore_errors=True)
                return self.send(200, report)
            if path == "/api/custom":
                stage = str(request.get("stage", "P6")).upper()
                if stage not in ("P4", "P5", "P6", "P7"):
                    raise ValueError("自定义测试支持 P4–P7")
                programs = request.get("programs", [])
                generate = request.get("generate")
                if generate:
                    custom.parse_customs(request.get("customs", ""))
                    programs = []
                elif not programs:
                    raise ValueError("请至少提供一个测试程序")
                else:
                    # 先在同步阶段检查一遍汇编和参考模型，错误立即返回
                    custom.prepare(stage, programs, request.get("customs", ""))
                job_id = uuid.uuid4().hex
                job_dir = SUBMISSIONS / job_id
                job_dir.mkdir(parents=True)
                source, uploaded = receive_source(request, job_dir, stage)
                (job_dir / "custom_tests.json").write_text(json.dumps({"programs": programs, "customs": request.get("customs", ""),
                                                                       "generate": request.get("generate")},
                                                                      ensure_ascii=False, indent=1), encoding="utf-8")
                job = dict(id=job_id, kind="custom", problem=f"{stage}-{'GEN' if generate else 'CUSTOM'}", stage=stage, raw="CUSTOM", encoding="practice",
                           backend=toolchain.resolve_backend(request.get("backend")), state="queued", message="等待评测",
                           results=[], created=time.time(), files_meta=uploaded,
                           source_path=str(source) if request.get("source_path") else None,
                           _programs=programs, _customs=request.get("customs", ""), _generate=generate, source=str(source))
                start_job(job, source)
                return self.send(202, {"id": job_id})
            if path != "/api/jobs":
                return self.send(404, {"error": "地址不存在"})
            key = normalize(request.get("problem", ""))
            specs = manifest()
            if key not in specs:
                raise ValueError("题号不存在")
            spec = specs[key]
            encoding = request.get("encoding", "practice")
            if encoding not in ("practice", "original"):
                raise ValueError("编码选项错误")
            if encoding == "original" and not spec.get("original"):
                raise ValueError("没有已核实的原编码")
            job_id = uuid.uuid4().hex
            job_dir = SUBMISSIONS / job_id
            job_dir.mkdir(parents=True)
            source, uploaded = receive_source(request, job_dir, spec["stage"])
            backend = {"P0": "logisim", "P1": "icarus", "P2": "mars", "P3": "logisim"}.get(spec["stage"]) or toolchain.resolve_backend(request.get("backend"))
            if spec.get("broken"):
                raise ValueError("这道题的声明文件有误：" + spec["broken"])
            job = dict(id=job_id, kind="problem", problem=key, stage=spec["stage"], raw=spec["id"], encoding=encoding,
                       user=spec.get("kind") == "user",
                       backend=backend, seed=request.get("seed"), state="queued", message="等待评测", results=[],
                       created=time.time(), files_meta=uploaded, source=str(source),
                       source_path=str(source) if request.get("source_path") else None)
            start_job(job, source)
            return self.send(202, {"id": job_id})
        except (ValueError, KeyError, TypeError, OSError) as error:
            return self.send(400, {"error": str(error)})


def running_version(port):
    """端口上是不是已经有 CO Card 在运行（返回版本号）。"""
    try:
        from urllib.request import urlopen
        with urlopen(f"http://127.0.0.1:{port}/api/status", timeout=1.5) as r:
            data = json.loads(r.read().decode("utf-8"))
        return data.get("version") if data.get("app") == APP else None
    except Exception:
        return None


def open_browser(url):
    try:
        if os.name == "nt":
            os.startfile(url)
        else:
            import webbrowser
            webbrowser.open(url)
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8770")))
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    port = args.port
    for attempt in range(10):
        with socket.socket() as probe:
            probe.settimeout(.4)
            busy = probe.connect_ex(("127.0.0.1", port)) == 0
        if not busy:
            break
        running = running_version(port)
        if running:
            url = f"http://127.0.0.1:{port}"
            print(f"CO Card 已经在运行（{url}），直接打开网页。", flush=True)
            if not args.no_browser:
                open_browser(url)
            return
        print(f"端口 {port} 被其他程序占用（可能是别的评测机），改用 {port + 1}", flush=True)
        port += 1
    else:
        print("找不到可用端口，请关闭其他评测机窗口后重试。", flush=True)
        return
    SUBMISSIONS.mkdir(exist_ok=True)
    server = ThreadingHTTPServer((args.host, port), Handler)
    url = f"http://127.0.0.1:{port}"
    print("=" * 56, flush=True)
    print(f"  {APP} v{VERSION} 已启动：{url}", flush=True)
    print("  浏览器会自动打开；关闭这个窗口即可退出 CO Card。", flush=True)
    print("=" * 56, flush=True)
    for item in toolchain.status()["backends"]:
        print(("  [可用]   " if item["available"] else "  [不可用] ") + item["name"] + "：" + str(item["detail"]), flush=True)
    if not args.no_browser:
        threading.Thread(target=open_browser, args=(url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
