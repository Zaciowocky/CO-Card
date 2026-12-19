"""用户题库：user_problems/<阶段>_<名字>.py，每个文件声明一道新指令题，启动后自动出现在题库里。

文件格式（就是自定义测试页“新指令声明”的内容，外加几行题目信息）：

    STAGE = "P6"
    TITLE = "clz：前导零计数"
    DESCRIPTION = \"\"\"从 rs 的最高位开始统计连续的零……\"\"\"

    @instr("clz rd, rs", "000000 rs 00000 rd 00000 110011")
    def clz_(cpu, rd, rs):
        cpu.set_reg(rd, clz(R[rs]))
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import threading

from . import custom, instgen, toolchain

ROOT = toolchain.ROOT / "user_problems"          # 我的题库：同学自己写、自己保存的题
PACK = toolchain.ROOT / "problem_pack"           # 补充往年题：随评测机一起发布（只读，不会被保存按钮覆盖）
_cache = {}
_lock = threading.Lock()


def _meta(text):
    meta = {}
    for key in ("STAGE", "ID", "GROUP", "TITLE", "DESCRIPTION", "SOURCE", "NOTE"):
        m = re.search(rf'^{key}\s*=\s*(\"\"\"(.*?)\"\"\"|"([^"\n]*)"|\'([^\'\n]*)\')', text, re.S | re.M)
        if m:
            meta[key.lower()] = next(g for g in m.groups()[1:] if g is not None).strip()
    return meta


def file_of(spec):
    """题目对应的 .py 文件路径（补充往年题在 problem_pack，我的题库在 user_problems）。"""
    return (PACK if spec.get("pack") else ROOT) / spec["file"]


def load_all():
    """返回 {key: spec}。解析失败的文件也列出来（带错误信息），方便发现写错的题。"""
    out = {}
    for pack, folder in ((True, PACK), (False, ROOT)):
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.py")):
            spec = _load_one(path, pack)
            if spec:
                out[spec["key"]] = spec
    # 随包往年题按题号排，接在内置往年题后面
    return dict(sorted(out.items(), key=lambda kv: (not kv[1].get("pack"), kv[0])))


def _load_one(path, pack):
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    meta = _meta(text)
    stage = meta.get("stage", "P6").upper()
    if stage not in ("P4", "P5", "P6", "P7"):
        return None
    stem = path.stem[len(stage) + 1:] if path.stem.upper().startswith(stage + "_") else path.stem
    if pack and re.fullmatch(r"[A-Z]\d{2}", meta.get("id", "").upper()):
        pid = meta["id"].upper()                 # 随包往年题：接在内置往年题后面编号，如 Q28
    else:
        pid = ("X-" if pack else "U-") + re.sub(r"[^A-Za-z0-9_]", "_", stem)[:24].upper()
    titles = [t[2] for t in instgen.TEMPLATE]
    extras = custom.extra_tests(_strip_meta(text))
    titles += [t for t, _ in extras]
    bank_group = "我的题库" if not pack else ("模拟题" if meta.get("group") == "模拟题" else "往年题")
    spec = dict(id=pid, key=f"{stage}-{pid}", stage=stage, kind="user", generated=True, group="user", pack=pack,
                bank_group=bank_group,
                file=path.name, description=meta.get("description", ""),
                source=meta.get("source", "往年题" if pack else "我的题库"),
                other=meta.get("note", "") or "测试点由评测机按题库模板自动生成，期望由文件里的语义算出。", original=None,
                cases=[{"id": f"{i:02d}", "title": t, "cycles": 0} for i, t in enumerate(titles, 1)])
    try:
        cs = custom.parse_customs(_strip_meta(text))
        if not cs:
            raise ValueError("文件里没有 @instr 声明")
        c = cs[0]
        spec.update(name=c.name if pack else (meta.get("title") or c.name), title=meta.get("title", ""), format=c.syntax, rtl=c.source,
                    encoding_bits=_pattern(text, c.name))
    except Exception as error:
        spec.update(name=path.stem + "（声明有误）", format="", rtl=str(error), encoding_bits=None, broken=str(error))
    return spec


def _strip_meta(text):
    return re.sub(r'^(STAGE|ID|GROUP|TITLE|DESCRIPTION|SOURCE|NOTE)\s*=\s*(\"\"\".*?\"\"\"|"[^"\n]*"|\'[^\'\n]*\')', "", text, flags=re.S | re.M)


def _pattern(text, name):
    m = re.search(r'@instr\(\s*["\']' + re.escape(name) + r'\b[^"\']*["\']\s*,\s*["\']([^"\']+)["\']', text)
    return m.group(1) if m else None


def cases_for(spec, seed=2026):
    """生成（并缓存）这道题的测试点：24 个自动生成的 + 文件里 TESTS 手写的定向测试。"""
    path = file_of(spec)
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    key = (spec["key"], hashlib.sha1(text.encode()).hexdigest(), seed)
    with _lock:
        if key in _cache:
            return _cache[key]
    decl = _strip_meta(text)
    cs = custom.parse_customs(decl)
    programs, report = instgen.generate(spec["stage"], cs, seed=seed)
    extras = custom.extra_tests(decl)
    names = [n for n, _ in programs] + [t for t, _ in extras]
    cases, infos, folder = custom.prepare(spec["stage"], [dict(name=n, asm=a) for n, a in programs]
                                          + [dict(name=t, asm=a) for t, a in extras], decl)
    titles = [t[2] for t in instgen.TEMPLATE] + [t for t, _ in extras]
    for i, case in enumerate(cases, 1):
        case["id"] = f"{i:02d}"
        case["title"] = titles[i - 1]
    with _lock:
        _cache[key] = (cases, report)
    return cases, report


def save(stage, title, description, decl):
    stage = stage.upper()
    cs = custom.parse_customs(decl)
    if not cs:
        raise ValueError("请先写好新指令声明")
    name = re.sub(r"[^A-Za-z0-9_]", "_", cs[0].name)
    ROOT.mkdir(exist_ok=True)
    path = ROOT / f"{stage}_{name}.py"
    body = f'STAGE = "{stage}"\nTITLE = "{(title or cs[0].name).replace(chr(34), "")}"\n'
    body += 'DESCRIPTION = """' + (description or "").replace('"""', "'''") + '"""\n\n' + decl.strip() + "\n"
    path.write_text(body, encoding="utf-8")
    return path.name
