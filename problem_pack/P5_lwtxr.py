STAGE = "P5"
ID = "Q40"
TITLE = "lwtxr：读字后按最大值选目的寄存器"
SOURCE = "教学补充题 E05（作者虚构）"
DESCRIPTION = """有效地址 = base + 符号扩展的 offset，按字读出数据 d（地址保证字对齐）。令 k = max(d 的低 5 位, rt 字段的编号)。把 d 写入编号为 k 的寄存器。
例：rt 字段为 7，d=3 时写 $7（因为 max(3,7)=7）；d=12 时写 $12。k 为 0 时写入被丢弃。
目的寄存器由读到的数据决定，候选范围是编号从 rt 到 31 的所有寄存器，所以后面的指令在目的确定前要按这个范围判断冒险。"""
NOTE = """练习编码 I 型 op=0x14（与标准 MIPS 的这个操作码空间无关，纯练习用）。这是教学补充题，不是往年真题。"""

@instr("lwtxr rt, offset(base)", "010100 base rt offset16", writes="0..31")
def lwtxr(cpu, rt, base, offset):
    d = cpu.load(u32(R[base] + offset), 4)
    cpu.set_reg(max(d & 31, rt), d)
