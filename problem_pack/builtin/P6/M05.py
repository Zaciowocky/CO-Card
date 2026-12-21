# P6-M05 jsp：先把旧 $29 减 4，作为新栈顶；将本条指令地址加 8 写到新栈顶地址的整字，并把新栈顶写回 $29。执行延迟槽后按伪直接跳转方式跳到 target。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("jsp target", "110001 target26")
def jsp(cpu, target):
    sp = R[29]
    cpu.store(u32(sp - 4), 4, cpu.pc + 8)
    cpu.set_reg(29, sp - 4)
    cpu.jump(target)
