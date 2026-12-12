"""提交源码的整理：目录 / 单文件 / ZIP，统一安全检查。"""
from pathlib import Path
import re
import shutil
import zipfile

TB_NAME = re.compile(r"(^tb[_.]|_tb(?:_|\.)|^testbench|^mips_txt|^tb\.v$)", re.I)
FORBIDDEN = {
    # P4 / P5 的 CPU 自己读 code.txt、打印日志
    "P4": r"\$(finish|stop|fatal|fopen|system)\b",
    "P5": r"\$(finish|stop|fatal|fopen|system)\b",
    # P6 / P7 用外置 IM/DM，日志由评测 TB 采集
    "P6": r"\$(display|write|monitor|strobe|finish|stop|fatal|readmemh|readmemb|fopen|system)\b",
    "P7": r"\$(display|write|monitor|strobe|finish|stop|fatal|readmemh|readmemb|fopen|system)\b",
}
HINT = {
    "P4": "P4 的日志打印和 IM 读取可以保留，但不能自行结束仿真",
    "P5": "P5 的日志打印和 IM 读取可以保留，但不能自行结束仿真",
    "P6": "P6 使用外置 IM/DM，CPU 内不要打印、读文件或自行结束",
    "P7": "P7 使用外置 IM/DM，CPU 内不要打印、读文件或自行结束",
}


def strip_comments(text):
    return re.sub(r"//[^\n]*|/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)


def read_text(path):
    return decode_source(Path(path).read_bytes())[0]


def decode_source(data):
    """返回 (文本, 编码)。ISE 在中文 Windows 下按 GBK 显示，同学的工程常是 GBK；也兼容 UTF-8（带或不带 BOM）。"""
    if data.startswith(b"\xef\xbb\xbf"):
        try:
            return data[3:].decode("utf-8"), "utf-8-bom"
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8", "gbk"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            pass
    return data.decode("gb18030", errors="replace"), "gbk"


def original_bytes(path):
    """评测副本转换前的原始内容（ISE 要看到和课上一样的 GBK 字节）。"""
    info = ENCODINGS.get(str(Path(path).resolve()))
    return info[2] if info else Path(path).read_bytes()


# 评测副本的原始编码：{副本绝对路径: (编码, 是否含中文, 原始字节)}，供兼容检查提示和 ISE 编译使用
ENCODINGS = {}


def normalize_copy(path):
    """把评测用的副本统一成 UTF-8 + LF。随包 Icarus 按 UTF-8 读取源码，GBK 中文注释若不转换，
    会被当成非法字节替换掉，连带吞掉换行，导致下一行代码被当成注释（“换行错误”）。原工程文件不改动。"""
    path = Path(path)
    data = path.read_bytes()
    text, encoding = decode_source(data)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    ENCODINGS[str(path.resolve())] = (encoding, bool(re.search(r"[^\x00-\x7f]", text)), data)
    new = text.encode("utf-8")
    if new != data:
        path.write_bytes(new)


def extract_zip(source, dest, limit=20 * 1024 * 1024):
    total = 0
    with zipfile.ZipFile(source) as archive:
        for item in archive.infolist():
            name = item.filename
            # 兼容 Windows 资源管理器生成的 GBK 文件名
            if not item.flag_bits & 0x800:
                try:
                    name = name.encode("cp437").decode("gbk")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
            relative = Path(name.replace("\\", "/"))
            if relative.is_absolute() or ".." in relative.parts or ":" in name:
                raise ValueError("ZIP 内含不安全的路径：" + name)
            if item.is_dir() or relative.suffix.lower() not in (".v", ".vh", ".txt", ".asm"):
                continue
            if relative.suffix.lower() in (".txt", ".asm"):
                continue
            if any(part.startswith(".") or part == "__MACOSX" for part in relative.parts):
                continue
            total += item.file_size
            if total > limit:
                raise ValueError("源码解压后超过 20MB")
            path = dest / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(archive.read(item))


def copy_sources(source, dest):
    source = Path(source).expanduser().resolve()
    if source.is_file() and source.suffix.lower() == ".zip":
        extract_zip(source, dest)
    elif source.is_file() and source.suffix.lower() in (".v", ".vh"):
        shutil.copy2(source, dest / source.name)
    elif source.is_dir():
        paths = [p for p in source.rglob("*") if p.is_file() and p.suffix.lower() in (".v", ".vh")]
        paths = [p for p in paths if not any(part.startswith(".") or part in ("isim", "_xmsgs", "iseconfig", "xst")
                                             for part in p.relative_to(source).parts)]
        if len(paths) > 500:
            raise ValueError("源码文件过多，请只提交当前题的 RTL 工程目录")
        for path in paths:
            target = dest / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    else:
        raise ValueError("请选择源码目录、Verilog 文件或 ZIP")


def prepare_sources(stage, source, dest):
    """复制并检查源码，返回参与编译的 .v 列表（忽略工程自带 TB）。"""
    dest = Path(dest)
    copy_sources(source, dest)
    units, ignored = [], []
    pattern = FORBIDDEN.get(stage)
    # 工程目录下常有旧版本/练习副本（子文件夹里另有 mips.v）：取最上层的 mips.v，跳过含其他 mips.v 的子目录
    tops = [p for p in dest.rglob("*.v") if not TB_NAME.search(p.name)
            and re.search(r"\bmodule\s+mips\b", strip_comments(read_text(p)))]
    skip_dirs = []
    if len(tops) > 1:
        depth = min(len(p.relative_to(dest).parts) for p in tops)
        main = [p for p in tops if len(p.relative_to(dest).parts) == depth]
        if len(main) == 1:
            root = main[0].parent
            for other in tops:
                if other is main[0]:
                    continue
                rel = other.parent.relative_to(root) if root in other.parents or other.parent == root else None
                if rel is not None and rel.parts:
                    skip_dirs.append(root / rel.parts[0])
            skip_dirs = sorted(set(skip_dirs))
            ignored += [d.relative_to(dest).as_posix() + "/（子目录里另有 mips.v，已跳过）" for d in skip_dirs]
    for path in sorted(list(dest.rglob("*.v")) + list(dest.rglob("*.vh"))):
        normalize_copy(path)
    for path in sorted(dest.rglob("*.v")):
        if any(d == path.parent or d in path.parents for d in skip_dirs):
            continue
        if TB_NAME.search(path.name):
            ignored.append(path.name)
            continue
        text = read_text(path)
        stripped = strip_comments(text)
        # 有些同学把 testbench 起别的名字：没有端口且实例化 mips 的模块视为 TB。
        if re.search(r"\bmodule\s+\w+\s*;", stripped) and re.search(r"\bmips\s+\w+\s*\(", stripped) \
                and not re.search(r"\bmodule\s+mips\b", stripped):
            ignored.append(path.name)
            continue
        if pattern:
            bad = re.search(pattern, stripped)
            if bad:
                line = stripped[:bad.start()].count("\n") + 1
                raise ValueError(f"{path.name} 第 {line} 行含不允许的系统任务 ${bad.group(1)}；{HINT[stage]}")
        units.append(path)
    if not units:
        raise ValueError("没有找到 RTL .v 文件")
    tops = [p.name for p in units if re.search(r"\bmodule\s+mips\b", strip_comments(read_text(p)))]
    if len(tops) != 1:
        if not tops:
            raise ValueError("没有找到顶层 module mips")
        raise ValueError("找到多个 module mips：" + "、".join(tops) + "；不要把多个工程一起提交")
    return units, ignored
