# P6-Q19 lwer：清除有效地址最低两位后读出整字。读数加上旧 rt，结果与 0x0000001e 按位与，得到目的寄存器编号。把原始读数写入该偶数编号的寄存器。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwer rt, offset(base)", "111001 base rt offset16")
def lwer(cpu, rt, base, offset):
    full = cpu.load(u32(R[base] + offset) & 0xfffffffc, 4)
    cpu.set_reg((full + R[rt]) & 30, full)
