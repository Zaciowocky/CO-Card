"""ISE 兼容检查：静态规则 + ISE(fuse) 诊断解析 + Icarus 告警解析。

静态规则重点是“Icarus 能过、ISE 报错或行为不同”的写法，以及两边都不报错、但几乎一定是 bug 的写法。
每条结果：{level, source, file, line, code, message, hint}
level: error（ISE 会编译失败）/ warning（大概率是 bug 或两边行为不同）/ info
"""
from __future__ import annotations

from pathlib import Path
import re

from .sources import read_text

KEYWORDS = set("""
always and assign automatic begin buf bufif0 bufif1 case casex casez cell cmos config deassign default defparam design
disable edge else end endcase endconfig endfunction endgenerate endmodule endprimitive endspecify endtable endtask event
for force forever fork function generate genvar highz0 highz1 if ifnone incdir include initial inout input instance
integer join large liblist library localparam macromodule medium module nand negedge nmos nor noshowcancelled not
notif0 notif1 or output parameter pmos posedge primitive pull0 pull1 pulldown pullup pulsestyle_onevent
pulsestyle_ondetect rcmos real realtime reg release repeat rnmos rpmos rtran rtranif0 rtranif1 scalared
showcancelled signed small specify specparam strong0 strong1 supply0 supply1 table task time tran tranif0 tranif1 tri
tri0 tri1 triand trior trireg unsigned use uwire vectored wait wand weak0 weak1 while wire wor xnor xor
""".split())
DECL_KINDS = ("input", "output", "inout", "wire", "reg", "integer", "real", "time", "genvar", "parameter", "localparam",
              "tri", "wand", "wor", "supply0", "supply1", "event", "realtime", "tri0", "tri1", "uwire")

SV_RULES = [
    (r"\blogic\b", "SV_LOGIC", "使用了 SystemVerilog 的 logic 类型", "ISE 按 Verilog-2001 解析，会报 Syntax error。改成 wire 或 reg。"),
    (r"\balways_(ff|comb|latch)\b", "SV_ALWAYS", "使用了 SystemVerilog 的 always_ff / always_comb", "改成 always @(posedge clk) 或 always @(*)。"),
    (r"\b(typedef|enum|struct|union|interface|package|import|unique|priority)\b", "SV_KEYWORD", "使用了 SystemVerilog 关键字", "ISE 不支持，改用 parameter/localparam 和普通 case。"),
    (r"(?<![\w'])'[01xXzZ]\b", "SV_FILL", "使用了无位宽填充常量（如 '0 / '1）", "ISE 不支持，写成 32'b0 或 {32{1'b1}}。"),
    (r"\b\w+\s*(\+\+|--)(?=\s*[;)])|(?<![\w)\]])(\+\+|--)\s*\w+", "SV_INC", "使用了 ++ / -- 自增运算", "ISE 不支持，写成 i = i + 1。"),
    (r"\b\w+(?:\[[^\]]*\])?\s*(\+=|-=|\*=|\|=|&=|\^=|<<=|>>=)", "SV_COMPOUND", "使用了 += 之类的复合赋值", "ISE 不支持，写成 a = a + b。"),
    (r"\bfor\s*\(\s*(int|integer|genvar)\s+\w+", "SV_FOR_DECL", "在 for 括号里声明循环变量", "ISE 不支持，把 integer i; / genvar i; 提到外面声明。"),
    (r"\b(int|bit|byte|shortint|longint)\s+(\[|\w)", "SV_TYPE", "使用了 SystemVerilog 的 int/bit/byte 类型", "ISE 不支持，改用 integer 或 reg [n:0]。"),
    (r"\breturn\b", "SV_RETURN", "函数里使用了 return", "Verilog-2001 没有 return，给函数名赋值作为返回值。"),
    (r"\.\*", "SV_DOTSTAR", "使用了 .* 端口隐式连接", "ISE 不支持，逐个写 .port(signal)。"),
    (r"\bend\s*:\s*\w+", "SV_END_LABEL", "使用了 end : 标签 写法", "ISE 不支持 end 后带标签，删掉 end 后面的 : name。"),
    (r"\bassert\b|\bproperty\b", "SV_ASSERT", "使用了 SystemVerilog 断言", "ISE 不支持，删除或改成 if + 注释。"),
]


def _item(level, source, file, line, code, message, hint=""):
    return dict(level=level, source=source, file=file, line=line, code=code, message=message, hint=hint)


def _blank(text, pattern, flags=0):
    return re.sub(pattern, lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=flags)


def clean(text):
    """去掉注释与字符串（保留换行，行号不变）。"""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i)); i = j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(re.sub(r"[^\n]", " ", text[i:j])); i = j
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"' and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            j = min(j + 1, n)
            out.append('"' + " " * max(0, j - i - 2) + '"'); i = j
        else:
            out.append(c); i += 1
    return "".join(out)


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def rel(path, base):
    try:
        return Path(path).resolve().relative_to(Path(base).resolve()).as_posix()
    except ValueError:
        parts = Path(path).parts
        if "ise_src" in parts:          # ISE 用的原始字节镜像目录
            return "/".join(parts[parts.index("ise_src") + 1:])
        return Path(path).name


# ---------------------------------------------------------------- 模块级分析

def _split_modules(code):
    for m in re.finditer(r"\bmodule\s+(\w+)(.*?)\bendmodule\b", code, re.S):
        yield m.group(1), m.start(), m.end(), m.group(2), m.start(2)


def _declarations(body, offset):
    """返回 {name: 第一次声明的位置}，以及 header 中出现的端口名。"""
    decls = {}
    # 端口头（ANSI 或非 ANSI）：module x #(...) ( ... );
    header_end = body.find(";")
    header = body[:header_end] if header_end >= 0 else ""
    for name in re.findall(r"\b([A-Za-z_]\w*)\b", header):
        if name not in KEYWORDS:
            decls.setdefault(name, offset)
    rest_offset = offset + header_end + 1
    rest = body[header_end + 1:]
    stmt = re.compile(r"\b(" + "|".join(DECL_KINDS) + r")\b([^;]*);", re.S)
    for m in stmt.finditer(rest):
        kind, tail = m.group(1), m.group(2)
        # input/output 在 function/task 里也算（局部），无伤大雅
        tail = re.sub(r"\[[^\]]*\]", " ", tail)
        tail = re.sub(r"=\s*[^,]*", " ", tail) if kind not in ("parameter", "localparam") else re.sub(r"=\s*(\([^)]*\)|[^,])*", " ", tail)
        for name in re.findall(r"\b([A-Za-z_]\w*)\b", tail):
            if name in KEYWORDS or name in ("signed", "unsigned"):
                continue
            decls.setdefault(name, rest_offset + m.start())
    for m in re.finditer(r"\b(function|task)\s+(?:automatic\s+)?(?:signed\s+)?(?:\[[^\]]*\]\s*)?(?:integer\s+)?([A-Za-z_]\w*)", rest):
        decls.setdefault(m.group(2), rest_offset + m.start())
    for m in re.finditer(r"\bbegin\s*:\s*([A-Za-z_]\w*)", rest):
        decls.setdefault(m.group(1), rest_offset + m.start())
    return decls, header_end, rest_offset, rest


def _instances(rest):
    """module_name [#(...)] inst_name ( ... );"""
    found = []
    for m in re.finditer(r"\b([A-Za-z_]\w*)\s*(#\s*\((?:[^()]|\([^()]*\))*\))?\s*([A-Za-z_]\w*)\s*\(", rest):
        mod, inst = m.group(1), m.group(3)
        if mod in KEYWORDS or inst in KEYWORDS:
            continue
        found.append((mod, inst, m.start(), m.end()))
    return found


def analyze_module(file, code, name, start, body, body_offset, global_names, modules):
    items = []
    decls, header_end, rest_offset, rest = _declarations(body, body_offset)
    instances = _instances(rest)
    known = set(decls) | global_names | modules
    for mod, inst, s, e in instances:
        known.add(inst)
    # 1) 隐式线网：端口连接 .p(sig) 和 assign sig = ... 中未声明的名字
    for m in re.finditer(r"\.\s*([A-Za-z_]\w*)\s*\(\s*([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*\)", rest):
        sig = m.group(2)
        if sig not in known and sig not in KEYWORDS:
            items.append(_item("warning", "static", file, line_of(code, rest_offset + m.start(2)), "IMPLICIT_NET",
                               f"信号 {sig} 没有声明，被隐式当成 1 位 wire",
                               "ISE 和 Icarus 都不会报错，但高位会全部丢失。检查拼写或补上 wire [31:0] 声明。"))
            known.add(sig)
    for m in re.finditer(r"\bassign\s+([A-Za-z_]\w*)", rest):
        sig = m.group(1)
        if sig not in known:
            items.append(_item("warning", "static", file, line_of(code, rest_offset + m.start(1)), "IMPLICIT_NET",
                               f"assign 的目标 {sig} 没有声明，被隐式当成 1 位 wire", "补上带位宽的 wire 声明。"))
            known.add(sig)
    # 2) 先使用后声明：ISE 报 “is not declared”，Icarus 却能通过
    first_use = {}
    for m in re.finditer(r"(?<![.\w`$'])([A-Za-z_]\w*)\b", rest):
        word = m.group(1)
        if word in decls and decls[word] > rest_offset + m.start() and word not in first_use:
            # 排除声明语句本身中的名字
            first_use[word] = rest_offset + m.start()
    for word, pos in first_use.items():
        decl_pos = decls[word]
        # 声明语句里的出现会被当作“使用”，需确认 pos 不在声明语句中
        stmt_start = code.rfind(";", 0, decl_pos)
        if stmt_start < pos < decl_pos or pos >= decl_pos:
            continue
        items.append(_item("error", "static", file, line_of(code, pos), "USE_BEFORE_DECL",
                           f"{word} 在第 {line_of(code, pos)} 行使用，但到第 {line_of(code, decl_pos)} 行才声明",
                           "Icarus 允许，ISE 会报 “is not declared”。把声明移到使用之前。"))
    # 3) 无名 begin 块里声明变量
    for m in re.finditer(r"\bbegin\b(?!\s*:)\s*(integer|reg|wire|genvar)\b", rest):
        items.append(_item("error", "static", file, line_of(code, rest_offset + m.start(1)), "DECL_UNNAMED_BLOCK",
                           f"在没有名字的 begin 块里声明了 {m.group(1)}",
                           "Verilog-2001 只允许在具名块里声明：写成 begin : blk_name，或把声明移到模块级。"))
    return items


def lint_text(file, text, global_names, modules, stage=None):
    items = []
    raw = text
    if raw.startswith("﻿"):
        items.append(_item("warning", "static", file, 1, "BOM", "文件带 UTF-8 BOM",
                           "部分 ISE 版本会在第 1 行报 Syntax error。用编辑器另存为“UTF-8 无 BOM”。"))
        raw = raw[1:]
    code = clean(raw)
    for pattern, code_name, message, hint in SV_RULES:
        for m in re.finditer(pattern, code):
            items.append(_item("error", "static", file, line_of(code, m.start()), code_name, message, hint))
    for m in re.finditer(r"[^\x00-\x7f]", code):
        items.append(_item("error", "static", file, line_of(code, m.start()), "NON_ASCII",
                           "注释和字符串以外出现了中文或全角字符（" + m.group(0) + "）",
                           "常见是全角分号、括号或空格，ISE 会报 Syntax error。"))
        break
    for m in re.finditer(r"`include\s+\"([^\"]+)\"", raw):
        path = m.group(1)
        if re.match(r"^[A-Za-z]:|^/", path):
            items.append(_item("warning", "static", file, line_of(raw, m.start()), "INCLUDE_ABS",
                               f"`include 使用了绝对路径 {path}", "换台电脑就找不到文件。改成只写文件名，并把 .vh 放在工程里。"))
    if stage in ("P4", "P5"):
        for m in re.finditer(r"\$readmem[hb]\s*\(\s*\"([^\"]+)\"", raw):
            if Path(m.group(1)).name.lower() != m.group(1).lower() or m.group(1).lower() != "code.txt":
                items.append(_item("warning", "static", file, line_of(raw, m.start()), "READMEM_PATH",
                                   f"$readmemh 读取的是 \"{m.group(1)}\"", "评测时 code.txt 放在仿真当前目录，请写成 $readmemh(\"code.txt\", ...)。"))
    if re.search(r"`default_nettype\s+none", code) and not re.search(r"`default_nettype\s+wire", code):
        items.append(_item("info", "static", file, 1, "NETTYPE", "设置了 `default_nettype none 但没有在文件末尾恢复",
                           "ISE 按文件顺序编译，会影响之后的其他文件。在文件末尾加 `default_nettype wire。"))
    for name, start, end, body, body_offset in _split_modules(code):
        items += analyze_module(file, code, name, start, body, body_offset, global_names, modules)
    return items


def encoding_items(paths, base):
    """原始编码提示：ISE 在中文 Windows 下按 GBK 打开源码。同类问题合并成一条。"""
    from .sources import ENCODINGS
    bom, utf8_cn = [], []
    for path in paths:
        encoding, has_cn, _ = ENCODINGS.get(str(Path(path).resolve()), (None, False, b""))
        if encoding == "utf-8-bom":
            bom.append(rel(path, base))
        elif encoding == "utf-8" and has_cn:
            utf8_cn.append(rel(path, base))
    names = lambda xs: "、".join(xs[:6]) + (f" 等 {len(xs)} 个文件" if len(xs) > 6 else "")
    items = []
    if bom:
        items.append(_item("warning", "static", bom[0], 1, "BOM", "带 UTF-8 BOM：" + names(bom),
                           "部分 ISE 版本会在第 1 行报 Syntax error。建议另存为 GBK（ANSI）或“UTF-8 无 BOM”。"))
    if utf8_cn:
        items.append(_item("warning", "static", utf8_cn[0], 1, "UTF8_CHINESE", "UTF-8 编码且含中文：" + names(utf8_cn),
                           "评测机能正常处理；但课上 ISE 按 GBK 打开，中文注释会显示成乱码，奇数个字节时还可能把行尾吞掉，"
                           "让下一行代码变成注释（换行错误）。建议用记事本或 VS Code 另存为 GBK（ANSI）编码。"))
    return items


def lint_files(units, base, stage=None):
    base = Path(base)
    texts = {}
    for path in sorted(set(units) | set(base.rglob("*.vh"))):
        try:
            texts[path] = read_text(path)
        except OSError:
            pass
    modules, module_files = set(), {}
    items = []
    items += encoding_items(list(texts), base)
    global_names = set()
    for path, text in texts.items():
        code = clean(text)
        for m in re.finditer(r"\bmodule\s+(\w+)", code):
            mod = m.group(1)
            if mod in module_files:
                items.append(_item("error", "static", rel(path, base), line_of(code, m.start()), "DUP_MODULE",
                                   f"模块 {mod} 在 {module_files[mod]} 和本文件里重复定义", "删掉多余的旧文件。"))
            module_files[mod] = rel(path, base)
            modules.add(mod)
        if path.suffix.lower() == ".vh":
            global_names |= set(re.findall(r"\b([A-Za-z_]\w*)\b", code))
    has_ts = {p: bool(re.search(r"`timescale", t)) for p, t in texts.items() if p.suffix.lower() == ".v"}
    if any(has_ts.values()) and not all(has_ts.values()):
        missing = [rel(p, base) for p, v in has_ts.items() if not v]
        items.append(_item("info", "static", missing[0], 1, "TIMESCALE", "部分文件有 `timescale，部分没有：" + "、".join(missing[:5]),
                           "一般不影响结果；统一在每个文件开头写 `timescale 1ns / 1ps 更稳妥。"))
    for path, text in texts.items():
        if path.suffix.lower() != ".v":
            continue
        items += lint_text(rel(path, base), text, global_names, modules, stage)
    return summarize(items, ise_checked=False)


def summarize(items, ise_checked):
    seen, unique = set(), []
    for item in items:
        key = (item["file"], item["line"], item["code"], item["message"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    order = {"error": 0, "warning": 1, "info": 2}
    unique.sort(key=lambda x: (order.get(x["level"], 3), x["file"], x["line"] or 0))
    counts = {k: sum(1 for x in unique if x["level"] == k) for k in order}
    return dict(items=unique[:300], counts=counts, ise_checked=ise_checked, truncated=len(unique) > 300)


# ---------------------------------------------------------------- ISE fuse 诊断

FUSE_LINE = re.compile(r'^(ERROR|WARNING):([\w]+):(\d+)\s*-\s*(?:"([^"]+)"\s*Line\s*(\d+):\s*)?(.*)$')
FUSE_HINTS = [
    (r"Syntax error near", "语法错误。最常见的原因：使用了 SystemVerilog 写法、少分号、begin/end 不配对，或全角字符。"),
    (r"is not declared", "未声明。注意 ISE 要求“先声明后使用”，Icarus 不要求。"),
    (r"is not connected to this instance", "端口没有连接。若是输入口，仿真时会是高阻 Z / 不定值 X。"),
    (r"truncated to fit", "位宽截断：右边位宽大于左边，高位被丢掉了。"),
    (r"Size mismatch in connection of port", "端口连接位宽不一致，多出来或缺少的位会被截断/补零。"),
    (r"does not have a driver", "这个信号没有驱动，仿真时为 Z / X。"),
    (r"sensitivity list|Sensitivity", "敏感列表不完整，组合逻辑请用 always @(*)。"),
    (r"Procedural assignment to a non-register|non-register", "在 always 里给 wire 赋值：改成 reg。"),
    (r"Concurrent assignment to a non-net", "assign 的目标是 reg：改成 wire，或放进 always。"),
    (r"already declared|is already defined", "重复声明，检查是否既在端口头里又在模块体里声明了一次。"),
    (r"Cannot find|cannot find|could not find|not found", "找不到文件或模块。检查 `include 的文件名和模块名拼写。"),
    (r"never used|is never used", "该赋值的结果没有被使用（可以忽略）。"),
    (r"Port .* is not found|has no port", "实例连接了不存在的端口名，检查端口拼写。"),
]


def _fuse_hint(message):
    for pattern, hint in FUSE_HINTS:
        if re.search(pattern, message):
            return hint
    return ""


def parse_fuse(log, base):
    items = []
    for line in log.splitlines():
        m = FUSE_LINE.match(line.strip())
        if not m:
            continue
        level, tool, number, path, lineno, message = m.groups()
        if tool == "Security" or "glbl" in (path or ""):
            continue
        file = rel(path, base) if path else ""
        if file.endswith("_tb.v") or file.endswith("judge_tb.v") or file.startswith(".."):
            file = Path(path).name if path else ""
        items.append(_item("error" if level == "ERROR" else "warning", "ise", file, int(lineno) if lineno else None,
                           f"{tool}:{number}", message.strip(), _fuse_hint(message)))
    return items


def merge_fuse(report, log, base):
    report = report or summarize([], False)
    items = report["items"] + parse_fuse(log or "", base)
    return summarize(items, ise_checked=True)


# ---------------------------------------------------------------- Icarus 诊断

ICARUS_LINE = re.compile(r"^/?(.+?):(\d+):\s*(warning|error|sorry)?:?\s*(.*)$")
ICARUS_HINTS = [
    (r"unnamed block requires SystemVerilog", "无名 begin 块里不能声明变量（ISE 同样报错）：写成 begin : 名字，或把声明移到模块级。"),
    (r"requires SystemVerilog|SystemVerilog", "这是 SystemVerilog 写法，ISE 不支持。"),
    (r"implicit definition of wire", "隐式声明的 1 位 wire：几乎一定是拼写错误或漏了声明。"),
    (r"expects \d+ bit", "端口位宽和连接的信号位宽不一致。"),
    (r"Part select .* is selecting|out of bound", "位选越界，越界的位会变成 X。"),
    (r"Unable to bind", "名字没有声明（或拼写错误）。"),
    (r"syntax error", "语法错误：检查这一行和上一行的分号、括号、begin/end。"),
    (r"is not a valid l-value|not a valid l-value", "赋值目标类型不对：always 里赋值要用 reg，assign 要用 wire。"),
    (r"Unknown module type", "找不到这个模块：检查模块名拼写，或者文件没有一起提交。"),
    (r"timescale", "部分文件缺少 `timescale。"),
]


def _icarus_hint(message):
    for pattern, hint in ICARUS_HINTS:
        if re.search(pattern, message, re.I):
            return hint
    return ""


def _icarus_file(path):
    path = path.lstrip("/")
    while path.startswith("../"):
        path = path[3:]
    if path.startswith("src/"):
        path = path[4:]
    return path


def merge_icarus(report, lines, base):
    report = report or summarize([], False)
    items = list(report["items"])
    for line in lines or []:
        m = ICARUS_LINE.match(line.strip())
        if not m or "dynamic linking" in line or ":" not in line:
            continue
        path, lineno, level, message = m.groups()
        if path.endswith("judge_tb.v") or path.endswith("capture_tb.v") or path.endswith("probe_tb.v"):
            continue
        if message.startswith(":") or not message or "is sensitive to all bits" in message or "timescale" in message.lower():
            continue
        items.append(_item("warning", "icarus", _icarus_file(path), int(lineno), "IVL", message.strip(), _icarus_hint(message)))
    return summarize(items, ise_checked=report.get("ise_checked", False))


def compile_errors(diagnostics, base):
    """把编译失败的日志整理成带文件、行号、提示的列表。"""
    errors = []
    for line in (diagnostics or "").splitlines():
        s = line.strip()
        m = FUSE_LINE.match(s)
        if m and m.group(1) == "ERROR":
            level, tool, number, path, lineno, message = m.groups()
            errors.append(dict(file=rel(path, base) if path else "", line=int(lineno) if lineno else None,
                               message=message.strip(), hint=_fuse_hint(message), tool="ISE"))
            continue
        m = ICARUS_LINE.match(s)
        if m and (m.group(3) in ("error", "sorry") or "syntax error" in s or "error" in (m.group(4) or "").lower()[:12]):
            path, lineno, level, message = m.groups()
            if "dynamic linking" in s:
                continue
            errors.append(dict(file=_icarus_file(path), line=int(lineno), message=message.strip(),
                               hint=_icarus_hint(message), tool="Icarus"))
    seen, unique = set(), []
    for error in errors:
        key = (error["file"], error["line"], error["message"])
        if key not in seen:
            seen.add(key)
            unique.append(error)
    errors = unique
    # 附上源码片段
    for error in errors[:20]:
        if error["file"] and error["line"]:
            path = Path(base) / error["file"]
            if path.is_file():
                lines = read_text(path).splitlines()
                lo, hi = max(0, error["line"] - 3), min(len(lines), error["line"] + 2)
                error["snippet"] = [(i + 1, lines[i]) for i in range(lo, hi)]
    return errors[:20]
