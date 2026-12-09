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

ROOT = toolchain.ROOT / "user_problems"
_cache = {}
_lock = threading.Lock()


def _meta(text):
    meta = {}
    for key in ("STAGE", "TITLE", "DESCRIPTION", "SOURCE"):
        m = re.search(rf'^{key}\s*=\s*(\"\"\"(.*?)\"\"\"|"([^"\n]*)"|\'([^\'\n]*)\')', text, re.S | re.M)
        if m:
            meta[key.lower()] = next(g for g in m.groups()[1:] if g is not None).strip()
    return meta


def load_all():
    """返回 {key: spec}。解析失败的文件也列出来（带错误信息），方便发现写错的题。"""
    out = {}
    if not ROOT.is_dir():
        return out
    for path in sorted(ROOT.glob("*.py")):
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        meta = _meta(text)
        stage = meta.get("stage", "P6").upper()
        if stage not in ("P4", "P5", "P6", "P7"):
            continue
        stem = path.stem[len(stage) + 1:] if path.stem.upper().startswith(stage + "_") else path.stem
        pid = "U-" + re.sub(r"[^A-Za-z0-9_]", "_", stem)[:24].upper()
        spec = dict(id=pid, key=f"{stage}-{pid}", stage=stage, kind="user", generated=True, group="user",
                    file=path.name, description=meta.get("description", ""), source=meta.get("source", "我的题库"),
                    other="测试点由评测机按题库模板自动生成，期望由文件里的语义算出。", original=None,
                    cases=[{"id": f"{i:02d}", "title": t[2], "cycles": 0} for i, t in enumerate(instgen.TEMPLATE, 1)])
        try:
            cs = custom.parse_customs(_strip_meta(text))
            if not cs:
                raise ValueError("文件里没有 @instr 声明")
            c = cs[0]
            spec.update(name=meta.get("title") or c.name, format=c.syntax, rtl=c.source,
                        encoding_bits=_pattern(text, c.name))
        except Exception as error:
            spec.update(name=path.stem + "（声明有误）", format="", rtl=str(error), encoding_bits=None, broken=str(error))
        out[spec["key"]] = spec
    return out


def _strip_meta(text):
    return re.sub(r'^(STAGE|TITLE|DESCRIPTION|SOURCE)\s*=\s*(\"\"\".*?\"\"\"|"[^"\n]*"|\'[^\'\n]*\')', "", text, flags=re.S | re.M)


def _pattern(text, name):
    m = re.search(r'@instr\(\s*["\']' + re.escape(name) + r'\b[^"\']*["\']\s*,\s*["\']([^"\']+)["\']', text)
    return m.group(1) if m else None


def cases_for(spec, seed=2026):
    """生成（并缓存）这道题的测试点。"""
    path = ROOT / spec["file"]
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    key = (spec["key"], hashlib.sha1(text.encode()).hexdigest(), seed)
    with _lock:
        if key in _cache:
            return _cache[key]
    decl = _strip_meta(text)
    cs = custom.parse_customs(decl)
    programs, report = instgen.generate(spec["stage"], cs, seed=seed)
    cases, infos, folder = custom.prepare(spec["stage"], [dict(name=n, asm=a) for n, a in programs], decl)
    for i, case in enumerate(cases, 1):
        case["id"] = f"{i:02d}"
        case["title"] = instgen.TEMPLATE[i - 1][2]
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
