"""报错增强：把首个差异定位到汇编行，给出前后文和可能原因。只做提示，不影响判定。"""
from __future__ import annotations

from pathlib import Path
import re

LISTING_LINE = re.compile(r"^\s*([0-9a-fA-F]{8})\s+(?:([0-9a-fA-F]{8})\s+)?(.+?)\s*$")
PC_IN = re.compile(r"@?\b([0-9a-fA-F]{8})\b")
REG_EVT = re.compile(r"@?([0-9a-fA-F]{8}):?\s*\$\s*(\d+)\s*<=\s*([0-9a-fA-F|]+)")
MEM_EVT = re.compile(r"@?([0-9a-fA-F]{8}):?\s*\*\s*([0-9a-fA-F]{8})\s*<=\s*([0-9a-fA-F]+)")

LOADS = {"lb", "lbu", "lh", "lhu", "lw"}
STORES = {"sb", "sh", "sw"}
BRANCHES = {"beq", "bne", "bgez", "bgtz", "blez", "bltz", "j", "jal", "jr", "jalr", "eret"}
MDU_READ = {"mfhi", "mflo"}
MDU = {"mult", "multu", "div", "divu", "mthi", "mtlo"}


def load_listing(path):
    table = {}
    if not path or not Path(path).is_file():
        return table
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = LISTING_LINE.match(line)
        if m:
            text = m.group(3).strip()
            if m.group(2) and "$" not in text and re.match(r"^[a-z][a-z0-9.]*\s+\d", text):
                # P7 题库的清单写成 "mfc0 1, 12"，按机器码重新反汇编成 "$1, $12" 的写法（标签保留）
                try:
                    from core.custom import disassemble
                    dis = disassemble(int(m.group(2), 16))
                    label = re.search(r",\s*([A-Za-z_]\w*)\s*$", text)
                    if label and dis.split()[0] in ("beq", "bne", "blez", "bgtz", "bltz", "bgez"):
                        dis = dis.rsplit(",", 1)[0] + ", " + label.group(1)
                    if not dis.startswith(".word"):
                        text = dis
                except Exception:
                    pass
            table[int(m.group(1), 16)] = text
    return table


def _regs(text):
    """粗略解析一条汇编的 (助记符, 目的寄存器, 源寄存器列表)。兼容 '$5' 与 '5' 两种写法。"""
    text = re.sub(r"^\w+:\s*", "", text.strip())
    parts = text.replace("(", ",").replace(")", "").split(None, 1)
    if not parts:
        return "", None, []
    name = parts[0].lower()
    args = [a.strip() for a in (parts[1].split(",") if len(parts) > 1 else []) if a.strip()]

    def reg(a):
        a = a.lstrip("$")
        return int(a) if a.isdigit() and int(a) < 32 else None
    nums = [reg(a) for a in args]
    if name in ("add", "addu", "sub", "subu", "and", "or", "xor", "nor", "slt", "sltu", "sllv", "srlv", "srav"):
        return name, nums[0] if nums else None, [n for n in nums[1:3] if n is not None]
    if name in ("addi", "addiu", "andi", "ori", "xori", "slti", "sltiu"):
        return name, nums[0] if nums else None, [n for n in nums[1:2] if n is not None]
    if name == "lui":
        return name, nums[0] if nums else None, []
    if name in LOADS:
        return name, nums[0] if nums else None, [n for n in nums[-1:] if n is not None]
    if name in STORES:
        return name, None, [n for n in (nums[0], nums[-1]) if n is not None] if nums else []
    if name in ("beq", "bne"):
        return name, None, [n for n in nums[:2] if n is not None]
    if name == "jal":
        return name, 31, []
    if name == "jr":
        return name, None, [n for n in nums[:1] if n is not None]
    if name in MDU_READ:
        return name, nums[0] if nums else None, []
    if name in ("mult", "multu", "div", "divu"):
        return name, None, [n for n in nums[:2] if n is not None]
    if name in ("mthi", "mtlo"):
        return name, None, [n for n in nums[:1] if n is not None]
    if name == "mfc0":
        return name, nums[0] if nums else None, []
    if name == "mtc0":
        return name, None, [n for n in nums[:1] if n is not None]
    # 未知（新指令）：第一个寄存器当目的，其余当源
    regs = [n for n in nums if n is not None]
    return name, regs[0] if regs else None, regs[1:]


def _pcs(text):
    return [int(x, 16) for x in PC_IN.findall(text or "")]


def _asm(listing, pc):
    return listing.get(pc, "")


def _producer_chain(listing, pc, sources, depth=4):
    """静态顺序上，往前找最近写这些源寄存器的指令（距离 1~depth）。"""
    found = []
    for k in range(1, depth + 1):
        prev = pc - 4 * k
        if prev not in listing:
            break
        name, dst, _ = _regs(listing[prev])
        if dst and dst in sources:
            found.append((k, prev, listing[prev], dst))
            sources = [s for s in sources if s != dst]
        if name in BRANCHES and k > 1:
            break
    return found


def enrich(stage, result, case, output, listing):
    listing = listing or {}
    hints = result.setdefault("hints", [])
    expected, actual = str(result.get("expected", "")), str(result.get("actual", ""))
    status, message = result.get("status"), result.get("message", "")
    exp_pcs, act_pcs = _pcs(expected), _pcs(actual)
    where = []
    if exp_pcs:
        where.append(dict(role="期望", pc=f"{exp_pcs[0]:08x}", asm=_asm(listing, exp_pcs[0])))
    if act_pcs and (not exp_pcs or act_pcs[0] != exp_pcs[0]):
        where.append(dict(role="实际", pc=f"{act_pcs[0]:08x}", asm=_asm(listing, act_pcs[0])))
    if where:
        result["where"] = where
    pc = exp_pcs[0] if exp_pcs else None
    if pc is not None and listing:
        result["window"] = [dict(pc=f"{p:08x}", asm=listing[p], focus=p == pc)
                            for p in range(pc - 16, pc + 12, 4) if p in listing]

    if "UNKNOWN" in message or "UNKNOWN" in actual or "unknown" in message.lower() or "JUDGE_UNKNOWN" in message:
        hints.append("出现了 X/Z：通常是某个流水线寄存器、控制信号或写使能在 reset 后没有清零，或者有信号没被驱动。")
    if "BAD_ADDRESS" in message or "dm_address" in str(result.get("detail", "")):
        hints.append("DM 写地址越界或为 X：检查 ALU 地址计算、M 级地址是否来自正确的流水寄存器。")

    if actual == "未发生":
        if status == "TLE" and result.get("index") == 1:
            hints.append("CPU 从头到尾一条写入都没有：先检查复位后 PC 是否为 0x3000、i_inst_addr 是否接对、"
                         "复位信号是否在 TB 释放后变低，以及写使能能否被拉高。")
        elif status == "TLE":
            hints.append("前面的写入都正确，但后面停住了：常见原因是阻塞条件一直为真（流水线死锁），或者跳转后 PC 跑飞进了死循环。")
        else:
            hints.append("这条写入没有发生：检查该指令的写使能（RegWrite/MemWrite）是否正确生成并沿流水线传递。")
        if pc is not None:
            name, dst, srcs = _regs(listing.get(pc, ""))
            if name:
                hints.append(f"缺失的写入来自 {name}（@{pc:08x}）。如果这是新加的指令，先确认译码能识别它的 opcode/funct。")
    m_exp, m_act = REG_EVT.search(expected), REG_EVT.search(actual)
    if m_exp and m_act:
        epc, ereg, evals = int(m_exp.group(1), 16), int(m_exp.group(2)), m_exp.group(3).lower().split("|")
        apc, areg, aval = int(m_act.group(1), 16), int(m_act.group(2)), m_act.group(3).lower()
        name, dst, srcs = _regs(listing.get(epc, ""))
        if apc != epc and areg == ereg and aval in evals:
            hints.append("值和寄存器都对，但 PC 不对：w_inst_addr（或打印用的 PC）没有跟着这条指令沿流水线传到 W 级。")
        elif apc != epc:
            other = listing.get(apc, "")
            mine = listing.get(epc, "") or "该指令"
            if apc > epc:
                hints.append(f"期望 @{epc:08x}（{mine}）先写 ${ereg}，但 CPU 跳过了它，直接写了后面 @{apc:08x}（{other or '?'}）的结果："
                             "这条指令没有写回。若是新指令，先检查译码是否识别了它、写使能和目的寄存器是否正确。")
            else:
                hints.append(f"实际写入来自 @{apc:08x}（{other or '不在程序清单中'}），而期望是 @{epc:08x}（{mine}）："
                             "可能执行了不该执行的指令（跳转/分支目标、冲刷或延迟槽处理错误），或者同一条指令被重复写回。")
        elif areg != ereg:
            if ereg == 31 or areg == 31:
                hints.append("写回的寄存器号不对，涉及 $31：检查 jal 类指令的 RegDst 选择。")
            else:
                hints.append(f"写回寄存器号不对（期望 ${ereg}，实际 ${areg}）：检查 RegDst（rd / rt / 31）选择，或新指令的目的寄存器条件。")
        elif aval not in evals:
            try:
                diff = (int(aval, 16) - int(evals[0], 16)) & 0xffffffff
            except ValueError:
                diff = None
            if (name in ("jal", "jalr") or ereg == 31) and diff in (4, 0xfffffffc):
                hints.append("链接地址差了 4：有延迟槽的 jal/jalr 应写入 PC+8（P4 无延迟槽才是 PC+4）。")
            if name in LOADS:
                hints.append("load 的结果不对：检查字节/半字选择（地址低两位）和符号扩展；如果数值是更早的内存内容，可能是 store→load 的写入还没生效。")
            if name in MDU_READ:
                hints.append("mfhi/mflo 读错：检查乘除结果写 HI/LO 的时机、Busy/Start 阻塞，以及 mthi/mtlo 的转发。")
            if name == "mfc0":
                cp0 = {12: "SR", 13: "Cause", 14: "EPC", 15: "PRId"}
                m = re.search(r"\$?(\d+)\s*$", listing.get(epc, ""))
                which = cp0.get(int(m.group(1)), "") if m else ""
                hints.append(f"mfc0 读到的 {which or 'CP0 寄存器'} 不对：检查它的复位值、mtc0 写入的可写位掩码、"
                             "异常/中断进入时的更新，以及 mtc0→mfc0 之间的转发或阻塞。课上题常会改 SR/Cause 的复位值或可写位。")
            if srcs and name != "mfc0":
                chain = _producer_chain(listing, epc, list(srcs))
                for k, ppc, ptext, preg in chain:
                    pname = _regs(ptext)[0]
                    kind = "load-use，需要阻塞一拍" if pname in LOADS and k == 1 else (
                        "需要从 E/M/W 级转发" if k <= 3 else "")
                    hints.append(f"该指令的源寄存器 ${preg} 由 {k} 条之前的 {ptext}（@{ppc:08x}）产生{('：' + kind) if kind else ''}。"
                                 "实际值不对时，优先检查这条通路的转发/阻塞。")
            older = _older_values(case, ereg, epc)
            if older and aval in older and name != "mfc0":
                hints.append(f"实际值 0x{aval} 等于 ${ereg} 之前写过的旧值，像是用了过期的数据（转发缺失或阻塞不够）。")
            if not [h for h in hints if not h.startswith("（")]:
                hints.append("寄存器和 PC 都对、只有值不同：检查该指令的运算本身，以及它的源操作数是否经过正确转发。")
    m_exp, m_act = MEM_EVT.search(expected), MEM_EVT.search(actual)
    if m_exp and m_act:
        if m_exp.group(2) != m_act.group(2):
            hints.append("写内存的地址不对：检查 store 的地址计算（基址寄存器是否经转发）和字对齐。")
        elif m_exp.group(3) != m_act.group(3):
            hints.append("写内存的数据不对：检查 store 的 rt 是否经转发（rt 在 M 级才用，可以晚一点转发），以及 sb/sh 的字节使能和数据摆放。")
    if "byteen" in expected and "byteen" in actual and expected.split("byteen=")[-1][:2] != actual.split("byteen=")[-1][:2]:
        hints.append("字节使能 byteen 不对：sb 按地址低 2 位选 1 个字节，sh 按 addr[1] 选高/低半字。")
    if "多余写入" in message:
        hints.append("程序该结束时仍有写入：可能是跳转/分支之后的错路指令没有被正确处理，或者某条写入被重复执行（阻塞时写使能没关）。")
    if "中断" in message or "handler" in message or "EPC" in message:
        hints.append("P7：检查 EPC/BD 的取值（受害指令在延迟槽时 EPC=PC-4）、macroscopic_pc 的选取，以及进入 handler 时清空的流水级。")
    if "复位" in message:
        hints.append("复位期间不应有任何写使能；复位后所有流水寄存器、CP0 和 Timer 都要回到初值。")
    # 去重
    seen, unique = set(), []
    for h in hints:
        if h not in seen:
            seen.add(h)
            unique.append(h)
    result["hints"] = unique[:6]
    return result


def _older_values(case, reg, before_pc):
    values = set()
    for line in case.get("expected_lines") or []:
        m = REG_EVT.search(line)
        if not m:
            continue
        if int(m.group(1), 16) == before_pc and int(m.group(2)) == reg:
            break
        if int(m.group(2)) == reg:
            values.add(m.group(3).lower())
    values.add("00000000")
    return values
