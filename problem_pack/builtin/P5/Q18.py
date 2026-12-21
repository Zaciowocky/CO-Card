# P5-Q18 lwoc：偏移符号扩展后左移两位再加基址，读取整字。读数最高位为零时写到读数最低四位指定的寄存器，否则写到 rt。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwoc rt, offset(base)", "111100 base rt offset16")
def lwoc(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset * 4), 4)
    if word >> 31:
        cpu.set_reg(rt, word)
    else:
        cpu.set_reg(word & 15, word)
