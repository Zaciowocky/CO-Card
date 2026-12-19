"""题库管理：把出题页写好的新指令题加入题库（往年题 / 模拟题 / 我的题库），以及编辑、删除。

- 往年题、模拟题：写到 problem_pack/<阶段>_<指令>.py，带题号（往年题 Qnn、模拟题 Mnn，接着内置题往下编）。
- 我的题库：写到 user_problems/<阶段>_<指令>.py，题号 U-<指令>。
- 删除不真删：文件移到同目录的 _trash/ 里，加上时间戳，误删了可以拿回来。
- 检查质量时自动补的测试写在文件的 AUTO_TESTS 里（重新检查会整段覆盖），出题人手写的仍放在 TESTS。
"""
from __future__ import annotations

import importlib.util
import json
import re
import time

from . import asm, custom, toolchain, userprob

GROUPS = {"past": "往年题", "mock": "模拟题", "mine": "我的题库"}
PREFIX = {"past": "Q", "mock": "M"}
P7_ONLY = {"mfc0", "mtc0", "eret", "syscall"}


# ---------------------------------------------------------------- 已有题号与编码

def _builtin(stage):
    """内置题：[(题号, 指令名, ('op'|'funct', 值))]。"""
    out = []
    path = toolchain.ROOT / stage.lower() / "problems.py"
    if path.is_file():
        spec = importlib.util.spec_from_file_location(f"bank_{stage}_problems", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for p in module.PROBLEMS:
            form, code = p["encoding"]
            out.append((p["id"], p["name"], ("funct", code) if form == "R" else ("op", code)))
    cases = toolchain.ROOT / stage.lower() / "cases.json"
    if cases.is_file():
        known = {i for i, _, _ in out}
        for pid in json.loads(cases.read_text(encoding="utf-8")):
            if pid not in known:
                out.append((pid, pid, None))
    return out


def slot_of(pattern):
    """32 位编码图样占用的槽：R 型看 funct，SPECIAL2 看 funct，其余看 op。"""
    tokens = (pattern or "").split()
    if not tokens or not re.fullmatch(r"[01]{6}", tokens[0]):
        return None
    op = int(tokens[0], 2)
    last = tokens[-1]
    if op in (0, 0x1c) and re.fullmatch(r"[01]{6}", last):
        return ("funct" if op == 0 else "funct2", int(last, 2))
    return ("op", op)


def _base_slots(stage):
    out = {}
    for name, (form, op, fn, _) in asm.BASE.items():
        if stage != "P7" and name in P7_ONLY:
            continue
        if form == "R":
            out[("funct", fn)] = name
        elif form == "B1":
            out[("op", 1)] = "bltz/bgez"
        else:
            out[("op", op)] = name
    return out


def used(stage, exclude_file=None):
    """该阶段已占用的题号和编码：dict(ids={题号: 名字}, slots={槽: [名字]})。exclude_file：正在编辑的那道题的文件路径。"""
    ids, slots = {}, {}
    for pid, name, slot in _builtin(stage):
        ids[pid] = name
        if slot:
            slots.setdefault(slot, []).append(f"{name}（内置 {pid}）")
    for key, spec in userprob.load_all().items():
        if spec["stage"] != stage or spec.get("broken") or (exclude_file and userprob.file_of(spec) == exclude_file):
            continue
        ids[spec["id"]] = spec["name"]
        slot = slot_of(spec.get("encoding_bits"))
        if slot:
            where = "我的题库" if not spec.get("pack") else spec.get("bank_group", "往年题")
            slots.setdefault(slot, []).append(f"{spec['name']}（{where} {spec['id']}）")
    return dict(ids=ids, slots=slots)


def next_id(stage, group, exclude_file=None):
    if group not in PREFIX:
        return ""
    p = PREFIX[group]
    nums = [int(i[1:]) for i in used(stage, exclude_file)["ids"] if re.fullmatch(p + r"\d{2}", i)]
    return f"{p}{max(nums, default=0) + 1:02d}"


def check(stage, group, pid, pattern, exclude_file=None):
    """返回 (错误, 提醒)。错误会拦住保存，提醒只是告诉出题人。"""
    errors, warnings = [], []
    if group not in GROUPS:
        errors.append("请选择分组：往年题、模拟题或我的题库")
        return errors, warnings
    u = used(stage, exclude_file)
    if group in PREFIX:
        if not re.fullmatch(PREFIX[group] + r"\d{2}", pid or ""):
            errors.append(f"{GROUPS[group]}的题号要写成 {PREFIX[group]} 加两位数字，比如 {next_id(stage, group, exclude_file)}")
        elif pid in u["ids"]:
            errors.append(f"题号 {pid} 已经被 {u['ids'][pid]} 用了，可以用 {next_id(stage, group, exclude_file)}")
    slot = slot_of(pattern)
    if slot is None:
        warnings.append("没能从编码里认出 op / funct，跳过了编码冲突检查")
        return errors, warnings
    name = f"{'funct' if slot[0] != 'op' else 'op'}=0x{slot[1]:02x}" + ("（SPECIAL2）" if slot[0] == "funct2" else "")
    base = _base_slots(stage).get(slot)
    if base:
        errors.append(f"编码 {name} 和基础指令 {base} 冲突")
    if u["slots"].get(slot):
        msg = f"编码 {name} 和 {'、'.join(u['slots'][slot])} 相同"
        (warnings if group == "mine" else errors).append(msg + ("" if group != "mine" else "（只在我的题库里，可以保留）"))
    return errors, warnings


def free_slot(stage, pattern, exclude_file=None):
    """给一个冲突的编码找空位：同类槽里第一个没被占用的值。"""
    slot = slot_of(pattern)
    if slot is None:
        return None
    taken = set(_base_slots(stage)) | set(used(stage, exclude_file)["slots"])
    kind = slot[0]
    order = list(range(0x3f, 0x0f, -1)) + list(range(0x10))
    for v in order:
        if (kind, v) not in taken and not (kind == "op" and v in (0, 1, 0x1c)):
            return v
    return None


# ---------------------------------------------------------------- 读写文件

def _q(text):
    return (text or "").replace("\\", "\\\\").replace('"', "'").replace("\n", " ").strip()


def _block(text):
    return (text or "").replace('"""', "'''").strip()


def _decl_only(text):
    """去掉题目信息和 AUTO_TESTS，只剩指令声明（和出题人手写的 TESTS）。"""
    text = userprob._strip_meta(text)
    text = re.sub(r"^AUTO_TESTS\s*=\s*\[.*?^\]\s*$", "", text, flags=re.S | re.M)
    text = re.sub(r"^# 检查质量时自动补充的测试.*$", "", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def _auto_block(tests):
    if not tests:
        return ""
    out = ["", "# 检查质量时自动补充的测试（覆盖没走到的分支、抓出常见写错）。重新检查会整段覆盖。", "AUTO_TESTS = ["]
    for t in tests:
        out.append(f'    ("{_q(t["title"])}", """\n{t["asm"].rstrip()}\n"""),')
    out.append("]")
    return "\n".join(out) + "\n"


def save(stage, group, decl, title="", description="", source="", note="", pid="", auto_tests=(), replace=None):
    """写入题库，返回新题的 key。replace：正在编辑的那道题的 key（会把旧文件挪进回收站）。"""
    stage = stage.upper()
    cs = custom.parse_customs(decl)
    if not cs:
        raise ValueError("请先写好新指令声明")
    old = userprob.load_all().get(replace) if replace else None
    old_path = userprob.file_of(old) if old else None
    name = re.sub(r"[^A-Za-z0-9_]", "_", cs[0].name)
    folder = userprob.PACK if group in PREFIX else userprob.ROOT
    path = folder / f"{stage}_{name}.py"
    pattern = userprob._pattern(decl, cs[0].name)
    exclude = old_path
    if group == "mine":
        pid = ""
    errors, warnings = check(stage, group, pid, pattern, exclude)
    if errors:
        raise ValueError("；".join(errors))
    if path.exists() and path != old_path:
        raise ValueError(f"{GROUPS[group]}里已经有一道 {cs[0].name}（{path.name}）。要改它请先在题库里点“编辑”")
    head = [f'STAGE = "{stage}"']
    if group in PREFIX:
        head.append(f'ID = "{pid}"')
    if group == "mock":
        head.append('GROUP = "模拟题"')
    head.append(f'TITLE = "{_q(title) or cs[0].name}"')
    if source:
        head.append(f'SOURCE = "{_q(source)}"')
    head.append(f'DESCRIPTION = """{_block(description)}"""')
    if note:
        head.append(f'NOTE = """{_block(note)}"""')
    body = "\n".join(head) + "\n\n" + _decl_only(decl).strip() + "\n" + _auto_block(list(auto_tests))
    folder.mkdir(exist_ok=True)
    if old_path and old_path != path and old_path.exists():
        _trash(old_path)
    path.write_text(body, encoding="utf-8")
    custom.parse_customs(_decl_only(body))                   # 再解析一遍，确认写出去的文件没问题
    key = next((k for k, v in userprob.load_all().items() if userprob.file_of(v) == path), None)
    return dict(key=key, file=f"{folder.name}/{path.name}", warnings=warnings)


def _trash(path):
    bin_ = path.parent / "_trash"
    bin_.mkdir(exist_ok=True)
    target = bin_ / f"{path.stem}.{time.strftime('%Y%m%d-%H%M%S')}.py"
    path.replace(target)
    return target


def delete(key):
    spec = userprob.load_all().get(key)
    if not spec:
        raise ValueError("找不到这道题（内置题不能删除）")
    target = _trash(userprob.file_of(spec))
    return dict(trash=f"{target.parent.parent.name}/_trash/{target.name}")


def source(key):
    """编辑用：题目信息 + 声明（不含 AUTO_TESTS）+ 自动补充的测试。"""
    spec = userprob.load_all().get(key)
    if not spec:
        raise ValueError("找不到这道题")
    text = userprob.file_of(spec).read_text(encoding="utf-8-sig", errors="replace")
    meta = userprob._meta(text)
    group = "mine" if not spec.get("pack") else ("mock" if meta.get("group") == "模拟题" else "past")
    auto = custom.auto_tests(userprob._strip_meta(text))
    return dict(key=key, stage=spec["stage"], group=group, id=spec["id"] if group != "mine" else "",
                title=meta.get("title", ""), description=meta.get("description", ""), source=meta.get("source", ""),
                note=meta.get("note", ""), decl=_decl_only(text), auto_tests=[dict(title=t, asm=a) for t, a in auto])
