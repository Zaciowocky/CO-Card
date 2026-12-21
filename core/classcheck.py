"""生成的 .class 与 CO Card 参考模型是否一致：同一批程序分别在课程 MARS（cl 加载 class、coL1 输出轨迹）和
CO Card 的指令级模型上跑，逐条比较写寄存器 / 写内存。

为了两边跑的是同一份机器码，测试程序先用 CO Card 的汇编器汇编，再逐条反汇编成不含伪指令的 MARS 汇编，
跳转目标统一写成标签。
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import tempfile

from .asm import BASE
from .isa_sim import Machine, Unsupported, signed
from . import custom as custom_mod

LINE = re.compile(r"@([0-9a-fA-F]{8})\s*:\s*(\$\s*\d+|\*[0-9a-fA-F]{8})\s*<=\s*([0-9a-fA-F]{8})")


def _norm(line):
    m = LINE.search(line)
    if not m:
        return None
    pc, dst, val = m.groups()
    if dst.startswith("$"):
        dst = "$" + str(int(dst[1:].strip()))
    return f"@{pc.lower()}: {dst.lower()} <= {val.lower()}"


def to_mars_asm(code, customs, shapes):
    """code：{pc: word}（只取 0x3000 起连续的一段）。shapes：{name: [(kind, token)]}。"""
    pcs = sorted(pc for pc in code if pc < 0x4180)
    lines, targets = [], set()
    text = {}
    for pc in pcs:
        w = code[pc]
        op, rs, rt, rd, sh, fn, imm = w >> 26, (w >> 21) & 31, (w >> 16) & 31, (w >> 11) & 31, (w >> 6) & 31, w & 63, w & 0xffff
        out = None
        for c in customs:
            if c.matches(w):
                f = c.decode(w)
                parts = []
                for kind, tok in shapes[c.name]:
                    if kind in ("rs", "rt", "rd", "base"):
                        parts.append(f"${f.get('rs' if kind == 'base' else kind, 0)}")
                    elif kind == "label":
                        t = (pc + 4 + 4 * signed(f.get("imm", 0), 16)) & 0xffffffff
                        targets.add(t)
                        parts.append(("(", f"L{t:x}"))
                    elif kind in ("target", "target26", "instr_index"):
                        t = ((pc + 4) & 0xf0000000) | (f.get("target", 0) << 2)
                        targets.add(t)
                        parts.append(("(", f"L{t:x}"))
                    elif kind in ("shamt", "sa"):
                        parts.append(str(f.get("shamt", 0)))
                    else:
                        v = f.get("imm", 0)
                        parts.append(str(signed(v, 16)) if tok.startswith("-") else str(v))
                # offset(base)：按写法拼回去
                syntax = c.operands
                pieces = [x for x in re.split(r"([\s,()]+)", syntax) if x != ""]
                res, k = [], 0
                for p in pieces:
                    if re.fullmatch(r"[\s,()]+", p):
                        res.append(re.sub(r"\s+", "", p))
                    else:
                        v = parts[k]
                        res.append(v[1] if isinstance(v, tuple) else v)
                        k += 1
                out = c.name + " " + "".join(res)
                break
        if out is None:
            if w == 0:
                out = "nop"
            else:
                for name, (form, o, fcode, syntax) in BASE.items():
                    if form == "R" and op == 0 and fcode == fn:
                        regs = dict(rd=rd, rs=rs, rt=rt)
                        items = [x for x in re.split(r"[ ,]+", syntax) if x]
                        out = name + " " + ",".join(str(sh) if x == "shamt" else f"${regs[x]}" for x in items)
                        break
                    if form in ("I", "B") and o == op:
                        if "offset" in syntax:
                            out = f"{name} ${rt},{signed(imm, 16)}(${rs})"
                        elif form == "B":
                            t = (pc + 4 + 4 * signed(imm, 16)) & 0xffffffff
                            targets.add(t)
                            out = f"{name} ${rs},${rt},L{t:x}" if "rt" in syntax else f"{name} ${rs},L{t:x}"
                        elif name == "lui":
                            out = f"lui ${rt},{imm}"
                        elif name in ("andi", "ori", "xori"):
                            out = f"{name} ${rt},${rs},{imm}"
                        else:
                            out = f"{name} ${rt},${rs},{signed(imm, 16)}"
                        break
                    if form == "B1" and op == 1 and rt == fcode:
                        t = (pc + 4 + 4 * signed(imm, 16)) & 0xffffffff
                        targets.add(t)
                        out = f"{name} ${rs},L{t:x}"
                        break
                    if form == "J" and o == op:
                        t = ((pc + 4) & 0xf0000000) | ((w & 0x3ffffff) << 2)
                        targets.add(t)
                        out = f"{name} L{t:x}"
                        break
            if out is None:
                raise Unsupported(f"0x{pc:08x}：MARS 不认识 0x{w:08x}")
        # P4–P6 的 add / sub / addi 不检查溢出，MARS 的会报异常；换成不检查溢出的同义指令再交给 MARS
        out = re.sub(r"^(add|sub|addi)(\s)", lambda m: {"add": "addu", "sub": "subu", "addi": "addiu"}[m.group(1)] + m.group(2), out)
        text[pc] = out
    if not pcs:
        return ""
    last = pcs[-1]
    far = [t for t in targets if not 0x3000 <= t < 0x4180]
    if far:
        raise Unsupported(f"有分支目标 0x{far[0]:08x} 在程序范围外（只是没有执行到），MARS 汇编时写不出这个标签")
    pc = 0x3000
    while pc <= max([last] + [t for t in targets if t < 0x4180]):
        if pc in targets:
            lines.append(f"L{pc:x}:")
        lines.append("    " + text.get(pc, "nop"))
        pc += 4
    return "\n".join(lines) + "\n"


def mars_trace(java, jar, class_dir, names, asm_text, stage, timeout=60):
    env = {k: v for k, v in os.environ.items() if k not in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS")}
    with tempfile.TemporaryDirectory(prefix="cocard_cls_") as tmp:
        src = Path(tmp) / "t.asm"
        src.write_text(asm_text, encoding="utf-8")
        # MARS 的 jar 清单里 Class-Path 是 "."（相对 jar 所在目录），这里直接把 class 目录放进类路径
        cmd = [java, "-Djava.awt.headless=true", "-cp", str(jar) + os.pathsep + str(class_dir), "Mars", str(src),
               "nc", "mc", "CompactLargeText", "coL1", "200000"]
        if stage != "P4":
            cmd.append("db")
        for n in names:
            cmd += ["cl", f"{n}.class"]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                              env=env, cwd=str(class_dir))
        out = proc.stdout + "\n" + proc.stderr
    lines = [x for x in (_norm(l) for l in out.splitlines()) if x]
    errors = [l for l in out.splitlines() if re.search(r"error|exception|failed", l, re.I) and not LINE.search(l)]
    return lines, errors, out


def reference_trace(stage, code, customs):
    m = Machine(stage, code, customs, max_steps=200000)
    m.r[28], m.r[29] = 0x1800, 0x2ffc        # 课程 MARS（CompactLargeText）启动时的 $gp / $sp
    pcs = sorted(pc for pc in code if pc < 0x4180)
    finish = pcs[-1]
    m.run(finish)
    return [l for _, l in m.seq]


def compare(stage, text, java, jar, class_dir, programs, names, codes=()):
    """programs：[(标题, 汇编源码)]；codes：[(标题, {pc: 机器码})]（直接给机器码的测试程序）。
    返回 [(标题, ok, 说明)]。"""
    customs = custom_mod.parse_customs(text)
    from .classgen import shape, _signed_use
    import ast
    tree = ast.parse(text)
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    shapes = {}
    for c in customs:
        sem = funcs.get(getattr(c.func, "__name__", ""))
        _, _, _, operands = shape(c, _signed_use(sem) if sem else False)
        template = shape(c, _signed_use(sem) if sem else False)[0]
        toks = [t for t in re.split(r"[\s,()]+", template.partition(" ")[2]) if t]
        shapes[c.name] = [(k, tok) for (k, _), tok in zip(operands, toks)]
    results = []
    items = [(t, a, None) for t, a in programs] + [(t, None, c) for t, c in codes]
    for title, asm_text, given in items:
        try:
            code = given if given is not None else custom_mod.program_from_asm(stage, asm_text, customs)[0]
            want = reference_trace(stage, code, customs)
            masm = to_mars_asm(code, customs, shapes)
        except Unsupported as error:
            results.append((title, None, f"跳过：{error}"))
            continue
        got, errors, raw = mars_trace(java, jar, class_dir, names, masm, stage)
        # 同一条指令既写寄存器又写内存时，MARS 先打印寄存器；课程评测把两类写入分开比较，这里也分开比
        verdict = None
        for kind, label in ((": $", "寄存器"), (": *", "内存")):
            w = [x for x in want if kind in x]
            g = [x for x in got if kind in x]
            n = min(len(w), len(g))
            bad = next((i for i in range(n) if w[i] != g[i]), None)
            if bad is not None:
                verdict = f"第 {bad + 1} 条{label}写入不同：参考 {w[bad]}，MARS {g[bad]}"
            elif len(g) < len(w):
                verdict = f"MARS 只输出了 {len(g)} 条{label}写入，参考有 {len(w)} 条" + (f"；{errors[0]}" if errors else "")
            if verdict:
                break
        results.append((title, False, verdict) if verdict else (title, True, f"{len(want)} 条写入一致"))
    return results
