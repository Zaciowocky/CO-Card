# P6-Q17 lwmx：清除有效地址最低两位后读取整字。把读出的字与旧 rt 的值按 32 位有符号数比较。读数严格大于旧 rt 时向 5 号寄存器写入读数，否则向 4 号寄存器写入读数。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwmx rt, offset(base)", "110111 base rt offset16")
def lwmx(cpu, rt, base, offset):
    full = cpu.load(u32(R[base] + offset) & 0xfffffffc, 4)
    cpu.set_reg(5 if signed(full) > signed(R[rt]) else 4, full)
