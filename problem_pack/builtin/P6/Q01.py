# P6-Q01 blezalc：将 rs 的值按 32 位有符号数解释。小于等于零时，跳到 PC 相对目标，并把本条指令地址加 8 写入 31 号寄存器；否则不链接。两条路径均执行延迟槽。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("blezalc rs, label", "110000 rs 00000 offset16")
def blezalc(cpu, rs, label):
    if signed(R[rs]) <= 0:
        cpu.link(31)
        cpu.jump(label)
