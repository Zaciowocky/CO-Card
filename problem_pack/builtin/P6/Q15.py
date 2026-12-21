# P6-Q15 jap：把本条指令地址加 8 作为一个完整字写到旧栈顶寄存器 $29 指定的地址，再将 $29 减 4。执行延迟槽后跳到 target 指定的伪直接跳转地址。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("jap target", "110110 target26")
def jap(cpu, target):
    sp = R[29]
    cpu.store(sp, 4, cpu.pc + 8)
    cpu.set_reg(29, sp - 4)
    cpu.jump(target)
