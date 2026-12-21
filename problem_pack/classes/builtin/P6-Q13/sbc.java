import java.math.BigInteger;
import mars.Globals;
import mars.ProcessingException;
import mars.ProgramStatement;
import mars.mips.hardware.AddressErrorException;
import mars.mips.hardware.RegisterFile;
import mars.mips.instructions.InstructionLoad;
import mars.simulator.DelayedBranch;

/**
 * sbc：由 CO Card 根据题目的参考语义自动生成。
 * 在课程 MARS 里用 Settings → Load Instruction 选择本文件（命令行：java -jar Mars.jar cl sbc ...）。
 */
public class sbc implements InstructionLoad {
    public String getTemplate() { return "sbc $t1,$t2,$t3"; }
    public String getDescription() { return "P6-Q13 sbc\uff1a\u628a rs \u62c6\u6210\u56db\u4e2a\u5b57\u8282\uff0c\u6309\u4ece\u6700\u4f4e\u5b57\u8282\u5230\u6700\u9ad8\u5b57\u8282\u7684\u987a\u5e8f\u6392\u5217\u3002\u7edf\u8ba1\u6bcf\u4e2a\u5b57\u8282\u4e2d 1 \u7684\u4e2a\u6570\u3002rt \u4e3a\u5947\u6570\u65f6\uff0c\u6309\u8ba1\u6570\u4ece\u5c0f\u5230\u5927\u6392\u5217\uff1brt \u4e3a\u5076\u6570\u65f6\uff0c\u4ece\u5927\u5230\u5c0f\u6392\u5217\u3002\u8ba1\u6570\u76f8\u540c\u7684\u5b57\u8282\u4fdd\u6301\u539f\u5148\u987a\u5e8f\u3002\u6392\u597d\u540e\uff0c\u7b2c\u4e00\u9879\u4ecd\u653e\u5728\u7ed3\u679c\u7684\u6700\u4f4e\u5b57\u8282\uff0c\u6700\u540e\u4e00\u9879\u653e\u5728\u6700\u9ad8\u5b57\u8282\uff0c\u5199\u5165 rd\u3002"; }
    public String getFormatStr() { return "R"; }
    public String getEncoding() { return "000000 sssss ttttt fffff 00000 110111"; }

    public void simulate(ProgramStatement statement) throws ProcessingException {
        stmt = statement;
        thisPc = RegisterFile.getProgramCounter() - 4;
        nReg = 0; nStore = 0; hiloSet = false; jumpSet = false; annul = false; loopGuard = 0;
        int[] op = statement.getOperands();
        BigInteger v_rd = V(op[0]);
        BigInteger v_rs = V(op[1]);
        BigInteger v_rt = V(op[2]);
        run(
v_rd, v_rs, v_rt);
        commit();
    }

    private void run(BigInteger v_rd, BigInteger v_rs, BigInteger v_rt) throws ProcessingException {
        BigInteger v_a = ZERO;
        BigInteger v_v0 = ZERO;
        BigInteger v_v1 = ZERO;
        BigInteger v_v2 = ZERO;
        BigInteger v_v3 = ZERO;
        BigInteger v_up = ZERO;
        BigInteger v_k = ZERO;
        BigInteger v_j = ZERO;
        BigInteger v_swap = ZERO;
        BigInteger v_x = ZERO;
        BigInteger v_y = ZERO;
        v_a = reg(v_rs);
        v_v0 = and(v_a, V(255L));
        v_v1 = and(shr(v_a, V(8L)), V(255L));
        v_v2 = and(shr(v_a, V(16L)), V(255L));
        v_v3 = and(shr(v_a, V(24L)), V(255L));
        v_up = b(and(reg(v_rt), ONE).compareTo(ONE) == 0);
        BigInteger stop1 = V(3L), step1 = ONE;
        if (step1.signum() == 0) throw fail("range() 的步长不能为 0");
        for (BigInteger i1 = ZERO; inRange(i1, stop1, step1); i1 = i1.add(step1)) {
            v_k = i1;
            BigInteger stop2 = sub(V(3L), v_k), step2 = ONE;
            if (step2.signum() == 0) throw fail("range() 的步长不能为 0");
            for (BigInteger i2 = ZERO; inRange(i2, stop2, step2); i2 = i2.add(step2)) {
                v_j = i2;
                if (t(b(v_j.compareTo(ZERO) == 0))) {
                    v_x = v_v0;
                    v_y = v_v1;
                } else {
                    if (t(b(v_j.compareTo(ONE) == 0))) {
                        v_x = v_v1;
                        v_y = v_v2;
                    } else {
                        v_x = v_v2;
                        v_y = v_v3;
                    }
                }
                v_swap = (t(v_up) ? b(onesOf(v_x).compareTo(onesOf(v_y)) > 0) : b(onesOf(v_x).compareTo(onesOf(v_y)) < 0));
                if (t(v_swap)) {
                    if (t(b(v_j.compareTo(ZERO) == 0))) {
                        v_v0 = v_y;
                        v_v1 = v_x;
                    } else {
                        if (t(b(v_j.compareTo(ONE) == 0))) {
                            v_v1 = v_y;
                            v_v2 = v_x;
                        } else {
                            v_v2 = v_y;
                            v_v3 = v_x;
                        }
                    }
                }
            }
        }
        setReg(v_rd, or(or(or(v_v0, shl(v_v1, V(8L))), shl(v_v2, V(16L))), shl(v_v3, V(24L))));
    }



    // ======================== 以下是 CO Card 生成的运行时，照抄 Python 的整数语义 ========================
    private static final BigInteger ZERO = BigInteger.ZERO, ONE = BigInteger.ONE;
    private static final BigInteger M32 = BigInteger.ONE.shiftLeft(32).subtract(BigInteger.ONE);

    private ProgramStatement stmt;
    private int thisPc;
    private int[] wReg = new int[64];
    private int[] wVal = new int[64];
    private int nReg;
    private int[] sAddr = new int[64];
    private int[] sSize = new int[64];
    private int[] sVal = new int[64];
    private int nStore;
    private boolean hiloSet, jumpSet, annul;
    private int newHi, newLo, jumpTarget;
    private long loopGuard;

    private static BigInteger V(long x) { return BigInteger.valueOf(x); }
    private static BigInteger u(int x) { return BigInteger.valueOf(x & 0xffffffffL); }
    private static boolean t(BigInteger x) { return x.signum() != 0; }
    private static BigInteger b(boolean x) { return x ? ONE : ZERO; }
    private static int i32(BigInteger x) { return (int) x.and(M32).longValue(); }
    private static int small(BigInteger x) {
        if (x.bitLength() > 31) throw new IllegalArgumentException("数值过大：" + x);
        return x.intValue();
    }

    private ProcessingException fail(String message) { return new ProcessingException(stmt, message); }

    private static BigInteger add(BigInteger a, BigInteger b) { return a.add(b); }
    private static BigInteger sub(BigInteger a, BigInteger b) { return a.subtract(b); }
    private static BigInteger mul(BigInteger a, BigInteger b) { return a.multiply(b); }
    private static BigInteger and(BigInteger a, BigInteger b) { return a.and(b); }
    private static BigInteger or(BigInteger a, BigInteger b) { return a.or(b); }
    private static BigInteger xor(BigInteger a, BigInteger b) { return a.xor(b); }
    private static BigInteger shl(BigInteger a, BigInteger n) { return a.shiftLeft(small(n)); }
    private static BigInteger shr(BigInteger a, BigInteger n) { return a.shiftRight(small(n)); }
    private static BigInteger pow(BigInteger a, BigInteger n) { return a.pow(small(n)); }
    private BigInteger fdiv(BigInteger a, BigInteger b) throws ProcessingException {
        if (b.signum() == 0) throw fail("除数为 0");
        BigInteger[] qr = a.divideAndRemainder(b);
        if (qr[1].signum() != 0 && qr[1].signum() != b.signum()) return qr[0].subtract(ONE);
        return qr[0];
    }
    private BigInteger fmod(BigInteger a, BigInteger b) throws ProcessingException { return a.subtract(fdiv(a, b).multiply(b)); }
    private static boolean inRange(BigInteger i, BigInteger stop, BigInteger step) {
        return step.signum() > 0 ? i.compareTo(stop) < 0 : i.compareTo(stop) > 0;
    }

    private static BigInteger u32Of(BigInteger x) { return x.and(M32); }
    private static BigInteger signedOf(BigInteger x, BigInteger bits) {
        int n = small(bits);
        BigInteger m = ONE.shiftLeft(n).subtract(ONE);
        BigInteger v = x.and(m);
        return v.testBit(n - 1) ? v.subtract(ONE.shiftLeft(n)) : v;
    }
    private static BigInteger onesOf(BigInteger x) { return V(x.and(M32).bitCount()); }
    private static BigInteger clzOf(BigInteger x) { return V(32 - x.and(M32).bitLength()); }
    private static BigInteger ctzOf(BigInteger x) {
        BigInteger v = x.and(M32);
        return v.signum() == 0 ? V(32) : V(v.getLowestSetBit());
    }
    private static BigInteger absOf(BigInteger x) { return x.abs(); }
    private static BigInteger bitLength(BigInteger x) { return V(x.bitLength()); }
    private static BigInteger bitsOf(BigInteger x, BigInteger hi, BigInteger lo) {
        int h = small(hi), l = small(lo);
        return x.shiftRight(l).and(ONE.shiftLeft(h - l + 1).subtract(ONE));
    }
    private static BigInteger sextOf(BigInteger x, BigInteger width) { return signedOf(x, width).and(M32); }
    private static BigInteger zextOf(BigInteger x, BigInteger width) { return x.and(ONE.shiftLeft(small(width)).subtract(ONE)); }
    private static BigInteger catOf(BigInteger[] parts) {
        BigInteger v = ZERO;
        for (int i = 0; i < parts.length; i += 2) {
            int w = small(parts[i + 1]);
            v = v.shiftLeft(w).or(parts[i].and(ONE.shiftLeft(w).subtract(ONE)));
        }
        return v.and(M32);
    }
    private static BigInteger minOf(BigInteger[] xs) { BigInteger m = xs[0]; for (BigInteger x : xs) if (x.compareTo(m) < 0) m = x; return m; }
    private static BigInteger maxOf(BigInteger[] xs) { BigInteger m = xs[0]; for (BigInteger x : xs) if (x.compareTo(m) > 0) m = x; return m; }

    // ---- 读：寄存器读到的是这条指令执行前的值（写入都缓存到最后）
    private static BigInteger reg(BigInteger index) { return u(RegisterFile.getValue(index.and(V(31)).intValue())); }
    private static BigInteger hiValue() { return u(RegisterFile.getValue(33)); }
    private static BigInteger loValue() { return u(RegisterFile.getValue(34)); }
    private BigInteger load(BigInteger addr, BigInteger size, boolean sign) throws ProcessingException {
        int a = i32(addr), n = small(size);
        long v;
        try {
            if (n == 4) v = Globals.memory.getWord(a) & 0xffffffffL;
            else if (n == 2) v = Globals.memory.getHalf(a) & 0xffffL;
            else if (n == 1) v = Globals.memory.getByte(a) & 0xffL;
            else throw fail("cpu.load 的宽度只能是 1、2、4");
        } catch (AddressErrorException e) {
            throw new ProcessingException(stmt, e);
        }
        if (sign && n < 4 && ((v >> (8 * n - 1)) & 1) == 1) v = (v - (1L << (8 * n))) & 0xffffffffL;
        return V(v);
    }

    // ---- 写：先缓存
    private void setReg(BigInteger index, BigInteger value) {
        wReg[nReg] = index.and(V(31)).intValue();
        wVal[nReg] = i32(value);
        nReg++;
    }
    private void setHiLo(BigInteger hi, BigInteger lo) { hiloSet = true; newHi = i32(hi); newLo = i32(lo); }
    private void store(BigInteger addr, BigInteger size, BigInteger value) throws ProcessingException {
        int n = small(size);
        if (n != 1 && n != 2 && n != 4) throw fail("cpu.store 的宽度只能是 1、2、4");
        sAddr[nStore] = i32(addr); sSize[nStore] = n; sVal[nStore] = i32(value); nStore++;
    }
    private void jump(BigInteger target) { jumpSet = true; jumpTarget = i32(target); }
    private void link(BigInteger index) {
        boolean delayed = Globals.getSettings().getDelayedBranchingEnabled();
        setReg(index, u(thisPc + (delayed ? 8 : 4)));
    }

    // ---- 指令结束：按 CO Card 的顺序生效（先写内存，再写 HI/LO，最后写寄存器；然后处理跳转）
    private void commit() throws ProcessingException {
        try {
            for (int i = 0; i < nStore; i++) {
                if (sSize[i] == 4) Globals.memory.setWord(sAddr[i], sVal[i]);
                else if (sSize[i] == 2) Globals.memory.setHalf(sAddr[i], sVal[i] & 0xffff);
                else Globals.memory.setByte(sAddr[i], sVal[i] & 0xff);
            }
        } catch (AddressErrorException e) {
            throw new ProcessingException(stmt, e);
        }
        if (hiloSet) {
            RegisterFile.updateRegister(33, newHi);
            RegisterFile.updateRegister(34, newLo);
        }
        for (int i = 0; i < nReg; i++) RegisterFile.updateRegister(wReg[i], wVal[i]);
        boolean delayed = Globals.getSettings().getDelayedBranchingEnabled();
        if (jumpSet) {
            if (delayed && !annul) DelayedBranch.register(jumpTarget);
            else RegisterFile.setProgramCounter(jumpTarget);
        } else if (annul && delayed) {
            RegisterFile.setProgramCounter(thisPc + 8);       // 作废延迟槽：直接跳过下一条
        }
    }
}
