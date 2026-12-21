# P6-Q18 jabs：按有符号数求 rs 与 rt 的数学差的绝对值，取低 30 位并乘 4。再加上本条指令地址加 4、符号扩展偏移左移两位，得到延迟槽后的跳转地址。不写寄存器。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("jabs rs, rt, label", "111000 rs rt offset16")
def jabs(cpu, rs, rt, label):
    cpu.jump(label + ((abs(signed(R[rs]) - signed(R[rt])) & 0x3fffffff) << 2))
