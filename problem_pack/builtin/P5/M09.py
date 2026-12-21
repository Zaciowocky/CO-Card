# P5-M09 lwgate：整字读数与旧 rt 作有符号加法。仅当不溢出且数学和为奇数时，将和写入 rt。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwgate rt, offset(base)", "110110 base rt offset16")
def lwgate(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset), 4)
    total = signed(word) + signed(R[rt])
    if -0x80000000 <= total <= 0x7fffffff and total & 1:
        cpu.set_reg(rt, total)
