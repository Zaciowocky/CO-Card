# P6-M06 maddcu：rs 为奇数时，计算 rs、rt 的无符号乘积，加到旧 HI、LO 的 64 位值上，保留低 64 位写回。rs 为偶数时不启动运算，HI、LO 保持不变。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("maddcu rs, rt", "000000 rs rt 00000 00000 110011")
def maddcu(cpu, rs, rt):
    if R[rs] & 1:
        v = ((cpu.hi << 32) | cpu.lo) + R[rs] * R[rt]
        cpu.set_hilo(v >> 32, v)
