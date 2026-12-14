STAGE = "P6"
ID = "Q29"
TITLE = "jml：按 1 的个数奇偶决定是否跳转并链接"
SOURCE = "2026-12-06 课上回忆（Q29）"
DESCRIPTION = """统计旧 rs 中 1 的个数。
个数为奇数：把本条指令地址加 8 写入 rt，执行延迟槽后跳到 {(PC+4)[31:16], imm16[15:2], 2'b00}，也就是用延迟槽地址的高 16 位拼上 imm16 的 [15:2] 和两个 0。
个数为偶数：不跳转、不链接，并且作废延迟槽（PC+4 处的指令不执行），直接执行 PC+8。
rt 为 $0 时照常跳转，链接写入被丢弃。rs 在 D 级就要用到，rt 只写不读。"""
NOTE = """练习编码 I 型 op=0x3e。课上原编码为 op=0x34，与 lhonez 的练习编码相同，所以这里换了。
汇编里 imm 位置写一个标签即可，imm16 的低 2 位不参与跳转地址。"""

@instr("jml rs, rt, imm", "111110 rs rt imm16", imm_label=True)
def jml(cpu, rs, rt, uimm):
    if ones(R[rs]) & 1:
        cpu.link(rt)
        cpu.jump(((cpu.pc + 4) & 0xffff0000) | (uimm & 0xfffc))
    else:
        cpu.annul()

TESTS = [
    ("偶数个 1 作废延迟槽；奇数个 1 链接并跳转", """
    li $1, 0x80000001
    li $5, 0x1234
    jml $1, $5, t1
    ori $6, $0, 0x66
t1: ori $7, $0, 0x77
    li $1, 0x80000000
    jml $1, $5, t2
    ori $8, $0, 0x88
    ori $9, $0, 0x99
t2: ori $10, $0, 0xaa
"""),
    ("rt 为 $0 或 $31，rs 与 rt 相同，rs 为 $0", """
    li $1, 0x00000100
    jml $1, $0, a1
    ori $6, $0, 0x66
    ori $7, $0, 0x77
a1: jml $1, $31, a2
    ori $8, $0, 0x88
    ori $9, $0, 0x99
a2: jml $1, $1, a3
    ori $10, $0, 0xaa
    ori $11, $0, 0xbb
a3: jml $0, $2, a4
    ori $12, $0, 0xcc
a4: ori $13, $0, 0xdd
"""),
    ("rs 刚由 lw / 运算产生", """
    li $1, 0x00070000
    sw $1, 0x100($0)
    lw $2, 0x100($0)
    jml $2, $3, b1
    ori $4, $0, 0x44
    ori $5, $0, 0x55
b1: add $6, $1, $0
    jml $6, $7, b2
    ori $8, $0, 0x88
    ori $9, $0, 0x99
b2: ori $10, $0, 0xee
"""),
]
