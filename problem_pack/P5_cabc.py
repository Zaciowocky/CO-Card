STAGE = "P5"
ID = "Q33"
TITLE = "cabc：交叉拼接异或，按零的个数选跳转或写回"
SOURCE = "2025 P5X 回忆（练习册 题单 30）"
DESCRIPTION = """把 rs、rt 的字节交叉拼接成两个字：
cross1 = {rs[23:16], rt[7:0], rs[31:24], rt[15:8]}
cross2 = {rt[7:0], rs[23:16], rt[31:24], rs[15:8]}
令 x = cross1 异或 cross2。统计 x 的高 16 位中 0 的个数 cnt1，低 16 位中 0 的个数 cnt2。
两个个数相等时：跳到 PC + 4 + offset 左移两位，取消延迟槽，不写寄存器；
不相等时：把 x 写入 rt，顺序执行 PC+4（延迟槽照常执行）。
跳转与写回互斥：跳就不写，写就不跳。"""
NOTE = """练习编码 I 型 op=0x1e。命中时“跳转并取消延迟槽”。写回目的是 rt，rt 同时也是源。"""

@instr("cabc rs, rt, label", "011110 rs rt offset16", writes="rt")
def cabc(cpu, rs, rt, label):
    a, b = R[rs], R[rt]
    cross1 = (bits(a, 23, 16) << 24) | (bits(b, 7, 0) << 16) | (bits(a, 31, 24) << 8) | bits(b, 15, 8)
    cross2 = (bits(b, 7, 0) << 24) | (bits(a, 23, 16) << 16) | (bits(b, 31, 24) << 8) | bits(a, 15, 8)
    x = cross1 ^ cross2
    zeros_high = 16 - ones(x >> 16)
    zeros_low = 16 - ones(x & 0xffff)
    if zeros_high == zeros_low:
        cpu.jump(label)
        cpu.annul()
    else:
        cpu.set_reg(rt, x)
