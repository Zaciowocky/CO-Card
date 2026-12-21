# P6-Q16 fdiv：进行 32 位有符号除法。商向零截断并写入 LO，余数写入 HI。功能与 div 相同，运算时间缩短到 3 个周期。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("fdiv rs, rt", "000000 rs rt 00000 00000 111000")
def fdiv(cpu, rs, rt):
    a = signed(R[rs])
    b = signed(R[rt])
    if b == 0:
        raise ValueError("除数为零")
    q = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        q = -q
    cpu.set_hilo(a - q * b, q)
