# P6-M08 divabs：把两个输入按有符号数解释，分别求绝对值，将绝对值作为无符号数相除。商写 LO，余数写 HI。运算需要 5 个周期。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("divabs rs, rt", "000000 rs rt 00000 00000 110101")
def divabs(cpu, rs, rt):
    a = abs(signed(R[rs]))
    b = abs(signed(R[rt]))
    if b == 0:
        raise ValueError("除数为零")
    cpu.set_hilo(a % b, a // b)
