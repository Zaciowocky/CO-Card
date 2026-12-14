STAGE = "P5"
ID = "Q36"
TITLE = "bcl：两个目标地址比较，较小者走相对跳转"
SOURCE = "仓库 supplemented/P5_bcl_blog"
DESCRIPTION = """先算两个 32 位无符号地址：A = 本条指令地址 + (offset 左移两位)（注意比真正的相对目标少 4），B = rs + rt（取低 32 位）。无论比较结果如何，都把本条指令地址加 8 写入 31 号寄存器。
A 小于 B 时：跳到 PC + 4 + offset 左移两位，延迟槽正常执行；
否则（A 大于等于 B）：跳到 B，并且取消延迟槽。
A 和 B 的比较按无符号数；A 与 B 相等也走第二条路径。"""
NOTE = """练习编码 I 型 op=0x1a。第二条路径的目标由两个寄存器的和算出，自动生成的测试覆盖不到，所以后面带了几组手写的定向测试。"""

@instr("bcl rs, rt, label", "011010 rs rt offset16")
def bcl(cpu, rs, rt, label):
    a = u32(label - 4)                    # PC + (offset << 2)
    b = u32(R[rs] + R[rt])
    cpu.link(31)
    if a < b:
        cpu.jump(label)
    else:
        cpu.jump(b)
        cpu.annul()

TESTS = [
    ("A 大于 B：跳到寄存器之和，作废延迟槽", """
    ori $1, $0, c1
    move $2, $0
    bcl $1, $2, far1
    ori $3, $0, 0x33
    ori $4, $0, 0x44
c1: ori $5, $0, 0x55
    ori $6, $0, 0x66
far1: ori $7, $0, 0x77
"""),
    ("A 小于 B：相对跳转，延迟槽执行", """
    ori $1, $0, far2
    li $2, 4
    bcl $1, $2, far2
    ori $3, $0, 0x33
    ori $4, $0, 0x44
far2: ori $5, $0, 0x55
"""),
    ("A 等于 B：走寄存器和路径；和由两个寄存器相加", """
    ori $1, $0, e1
    addi $1, $1, -8
    li $2, 8
    bcl $1, $2, e2
    ori $3, $0, 0x33
e1: ori $4, $0, 0x44
    ori $5, $0, 0x55
e2: ori $6, $0, 0x66
"""),
]
