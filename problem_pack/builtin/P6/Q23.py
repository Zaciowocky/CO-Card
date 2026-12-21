# P6-Q23 lpx：清除有效地址最低两位后读取整字。把读数最低五位看作 0 至 31 的整数，找出不大于它的最大质数，作为目的寄存器编号，并写入原始读数。输入为 0 或 1 时目的为 0。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lpx rt, offset(base)", "111011 base rt offset16")
def lpx(cpu, rt, base, offset):
    full = cpu.load(u32(R[base] + offset) & 0xfffffffc, 4)
    x = full & 31
    p = 0
    for q in range(2, x + 1):
        prime = True
        for t in range(2, q):
            if q % t == 0:
                prime = False
        if prime:
            p = q
    cpu.set_reg(p, full)
