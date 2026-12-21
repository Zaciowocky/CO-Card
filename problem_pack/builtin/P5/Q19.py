# P5-Q19 addoi：rs 加符号扩展的立即数，先保留低 32 位，再将这个补码和取相反数，并转换成 32 位原码：最高位表示负号，低 31 位表示绝对值。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("addoi rt, rs, imm", "111101 rs rt imm16")
def addoi(cpu, rt, rs, simm):
    total = signed(u32(R[rs] + simm))
    if total == -0x80000000:
        raise ValueError("addoi 输入不在本册定义范围")
    neg = -total
    cpu.set_reg(rt, abs(neg) | (0x80000000 if neg < 0 else 0))
