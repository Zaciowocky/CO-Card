"""P2 MIPS 汇编题库：题面、Python 参考答案和测试数据生成。

每道题：
  id / name / title / group / source / steps / compare / description / io / other / sample
  solve(text) -> 期望输出
  gen(rng)    -> [(测试点 id, 标题, 输入文本), ...]

compare:
  "lines"  逐行比较，忽略每行末尾空白和末尾空行（课程平台的写法）
  "tokens" 只比较空白分隔的内容（输入输出格式是从回忆推断的题用这个，避免因换行方式误判）
"""
import random


def ints(text):
    return [int(x) for x in text.split()]


def lines_of(*values):
    return "\n".join(str(v) for v in values) + "\n"


# ---------------------------------------------------------------- 课下练习

def calculate_solve(text):
    parts = text.split()
    n = int(parts[0])
    order, count = [], {}
    for ch in parts[1:1 + n]:
        if ch not in count:
            order.append(ch)
            count[ch] = 0
        count[ch] += 1
    return "".join(f"{c} {count[c]}\n" for c in order)


def calculate_gen(rng):
    def make(n, alphabet):
        return lines_of(n, *[rng.choice(alphabet) for _ in range(n)])
    return [("sample", "样例", "5\na\nb\na\nb\nc\n"),
            ("one", "只有一个字符", "1\nz\n"),
            ("same", "全部相同", lines_of(100, *["q"] * 100)),
            ("few", "少量字母反复出现", make(40, "abc")),
            ("all26", "26 个字母都出现", lines_of(26, *rng.sample("abcdefghijklmnopqrstuvwxyz", 26))),
            ("max1", "n=100 随机", make(100, "abcdefghijklmnopqrstuvwxyz")),
            ("max2", "n=100 随机", make(100, "aeioubcd"))]


def add_solve(text):
    v = ints(text)
    n, m = v[0], v[1]
    a, b = v[2:2 + n * m], v[2 + n * m:2 + 2 * n * m]
    rows = []
    for j in range(m):
        rows.append(" ".join(str(a[i * m + j] + b[i * m + j]) for i in range(n)))
    return "The result is:\n" + "\n".join(rows)


def add_gen(rng):
    def make(n, m, lo=-1000, hi=1000):
        vals = [rng.randint(lo, hi) for _ in range(2 * n * m)]
        return lines_of(n, m, *vals)
    return [("sample", "2×3 小矩阵", lines_of(2, 3, 1, 2, 3, 4, 5, 6, 1, 1, 1, 1, 1, 1)),
            ("1x1", "1×1", make(1, 1)),
            ("row", "1×8 行向量", make(1, 8)),
            ("col", "8×1 列向量", make(8, 1)),
            ("rect", "3×7", make(3, 7)),
            ("max", "8×8", make(8, 8)),
            ("big", "8×8 大数值", make(8, 8, -(1 << 29), 1 << 29))]


def full2_solve(text):
    import itertools
    n = ints(text)[0]
    perms = list(itertools.permutations(range(1, n + 1)))
    return "".join(" ".join(map(str, p)) + "\n" for p in reversed(perms))


def full2_gen(rng):
    return [(f"n{n}", f"n = {n}", f"{n}\n") for n in (1, 2, 3, 4, 5, 6, 7)]


def sum_solve(text):
    n = ints(text)[0]
    total, f = 0, 1
    for i in range(1, n + 1):
        f = f * i & 0xFFFFFFFF
        total = total + f & 0xFFFFFFFF
    return str(total)


def sum_gen(rng):
    return [(f"n{n}", f"n = {n}", f"{n}\n") for n in (1, 5, 12, 13, 20, 33, rng.randint(40, 98), 99)]


def hanoi_solve(text):
    n = ints(text)[0]
    out = []

    def move(i, a, b):
        out.append(f"move disk {i} from {a} to {b}\n")

    def hanoi(base, a, via, to):
        if base == 0:
            move(base, a, via)
            move(base, via, to)
            return
        hanoi(base - 1, a, via, to)
        move(base, a, via)
        hanoi(base - 1, to, via, a)
        move(base, via, to)
        hanoi(base - 1, a, via, to)
    hanoi(n, "A", "B", "C")
    return "".join(out)


def hanoi_gen(rng):
    return [(f"n{n}", f"n = {n}", f"{n}\n") for n in (1, 2, 3, 5, 7, 9)]


def bsearch_solve(text):
    v = ints(text)
    m = v[0]
    arr = set(v[1:1 + m])
    n = v[1 + m]
    return "".join(("1" if q in arr else "0") + "\n" for q in v[2 + m:2 + m + n])


def bsearch_gen(rng):
    def make(m, n, span=10 ** 6):
        arr = sorted(rng.sample(range(-span, span), m))
        qs = [rng.choice(arr) if rng.random() < 0.5 else rng.randint(-span - 5, span + 5) for _ in range(n)]
        qs += [arr[0], arr[-1], arr[0] - 1, arr[-1] + 1]
        return lines_of(m, *arr, len(qs), *qs)
    return [("sample", "小数组", lines_of(5, 1, 3, 5, 7, 9, 4, 3, 4, 9, 10)),
            ("one", "只有一个元素", lines_of(1, 42, 3, 42, 41, 43)),
            ("small", "m=10", make(10, 20, 50)),
            ("mid", "m=200", make(200, 100)),
            ("max", "m=999", make(999, 200)),
            ("max2", "m=999 稠密", make(999, 300, 600))]


def flower_solve(text):
    m, n = ints(text)[:2]
    out = []
    for x in range(m, n):
        a, b, c = x // 100, x // 10 % 10, x % 10
        if a ** 3 + b ** 3 + c ** 3 == x:
            out.append(f"{x}\n")
    return "".join(out)


def flower_gen(rng):
    return [("sample", "样例 [100,160)", "100\n160\n"),
            ("all", "[100,999)", "100\n999\n"),
            ("edge", "[153,154)", "153\n154\n"),
            ("none", "没有水仙花数", "154\n370\n"),
            ("tail", "[370,408)", "370\n408\n"),
            ("rand", "随机区间", lines_of(*sorted(rng.sample(range(100, 1000), 2))))]


def josef_solve(text):
    n, m = ints(text)[:2]
    people = list(range(1, n + 1))
    out, pos = [], 0
    while people:
        pos = (pos + m - 1) % len(people)
        out.append(f"{people.pop(pos)}\n")
    return "".join(out)


def josef_gen(rng):
    return [("sample", "n=15 m=4", "15\n4\n"),
            ("one", "n=1", "1\n7\n"),
            ("m1", "m=1", "10\n1\n"),
            ("mid", "n=50 m=7", "50\n7\n"),
            ("max", "n=100 m=13", "100\n13\n"),
            ("bigm", "m 很大（要先取模）", f"100\n{rng.randint(10 ** 8, 2 ** 31 - 1)}\n"),
            ("bigm2", "m = 2147483647", "37\n2147483647\n")]


# ---------------------------------------------------------------- 往年课上题

def island_solve(text):
    v = ints(text)
    n, m = v[0], v[1]
    g = v[2:2 + n * m]
    total = 0
    for i in range(n):
        for j in range(m):
            if g[i * m + j] != 1:
                continue
            for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                x, y = i + di, j + dj
                if not (0 <= x < n and 0 <= y < m) or g[x * m + y] != 1:
                    total += 1
    return str(total)


def island_gen(rng):
    def make(n, m, p):
        return lines_of(n, m, *[1 if rng.random() < p else 0 for _ in range(n * m)])
    ring = [1] * 9
    ring[4] = 0
    return [("one", "1×1 陆地", "1\n1\n1\n"),
            ("water", "全是水", make(3, 4, 0)),
            ("ring", "陆地围住一格水", lines_of(3, 3, *ring)),
            ("line", "1×10", make(1, 10, 0.6)),
            ("full", "全是陆地", make(6, 9, 1)),
            ("rand1", "随机 10×10", make(10, 10, 0.5)),
            ("rand2", "随机 20×20", make(20, 20, 0.4)),
            ("rand3", "随机 13×20", make(13, 20, 0.7))]


def tree_solve(text):
    v = ints(text)
    n = v[0]
    pre, ino = v[1:1 + n], v[1 + n:1 + 2 * n]
    out = []

    def build(pl, pr, il, ir):
        if pl > pr:
            return
        root = pre[pl]
        k = ino.index(root, il, ir + 1)
        left = k - il
        build(pl + 1, pl + left, il, k - 1)
        build(pl + left + 1, pr, k + 1, ir)
        out.append(f"{root}\n")
    build(0, n - 1, 0, n - 1)
    return "".join(out)


def tree_gen(rng):
    def make(n, shape="rand"):
        vals = rng.sample(range(1, 10 * n + 10), n)
        pre, ino = [], []

        def gen(items):
            if not items:
                return
            if shape == "left":
                k = len(items) - 1
            elif shape == "right":
                k = 0
            else:
                k = rng.randrange(len(items))
            pre.append(items[k])
            # 中序：左子树、根、右子树
            gen(items[:k])
            ino.append(items[k])
            gen(items[k + 1:])
        import sys
        sys.setrecursionlimit(10000)
        gen(vals)
        return lines_of(n, *pre, *ino)
    return [("one", "只有根", "1\n5\n5\n"),
            ("small", "n=7", make(7)),
            ("left", "全是左孩子（链）", make(30, "left")),
            ("right", "全是右孩子（链）", make(30, "right")),
            ("mid", "n=60", make(60)),
            ("max", "n=200", make(200)),
            ("maxchain", "n=200 链", make(200, "left"))]


def kpal_solve(text):
    v = ints(text)
    n = v[0]
    arr, k = v[1:1 + n], v[1 + n]

    def dels(s):
        L = len(s)
        if L == 0:
            return 0
        dp = [[0] * L for _ in range(L)]
        for length in range(2, L + 1):
            for i in range(L - length + 1):
                j = i + length - 1
                if s[i] == s[j]:
                    dp[i][j] = dp[i + 1][j - 1] if length > 2 else 0
                else:
                    dp[i][j] = 1 + min(dp[i + 1][j], dp[i][j - 1])
        return dp[0][L - 1]
    return str(sum(dels(arr[r::k]) for r in range(k))) + "\n"


def kpal_gen(rng):
    def make(n, k, alpha=5):
        return lines_of(n, *[rng.randint(1, alpha) for _ in range(n)], k)
    return [("k1pal", "k=1 本身是回文", lines_of(5, 1, 2, 3, 2, 1, 1)),
            ("k1", "k=1", make(10, 1)),
            ("kn", "k=n 每组一个", make(8, 8)),
            ("one", "n=1", "1\n9\n1\n"),
            ("small", "n=12 k=3", make(12, 3, 3)),
            ("mid", "n=20 k=4", make(20, 4)),
            ("max", "n=30 k=2", make(30, 2, 4)),
            ("max2", "n=30 k=7", make(30, 7, 2))]


def split_solve(text):
    n = ints(text)[0]
    out = []

    def dfs(rest, low, path):
        if rest == 0:
            if len(path) > 1:
                out.append("+".join(map(str, path)) + "\n")
            return
        for x in range(low, rest + 1):
            path.append(x)
            dfs(rest - x, x, path)
            path.pop()
    dfs(n, 1, [])
    return "".join(out)


def split_gen(rng):
    return [(f"n{n}", f"n = {n}", f"{n}\n") for n in (2, 3, 5, 8, 12, 15, 18)]


def sort2_solve(text):
    v = ints(text)
    n = v[0]
    pairs = sorted(zip(v[1:1 + 2 * n:2], v[2:2 + 2 * n:2]))
    return "".join(f"{a} {b}\n" for a, b in pairs)


def sort2_gen(rng):
    def make(n, lo, hi):
        vals = [rng.randint(lo, hi) for _ in range(2 * n)]
        return lines_of(n, *vals)
    return [("one", "n=1", "1\n3\n4\n"),
            ("tie", "a 全相同", lines_of(4, 1, 9, 1, 3, 1, 7, 1, 3)),
            ("small", "n=10", make(10, 0, 5)),
            ("neg", "含负数", make(20, -50, 50)),
            ("max", "n=100", make(100, -1000, 1000)),
            ("rev", "整体逆序", lines_of(50, *sum(([50 - i, 50 - i] for i in range(50)), [])))]


def merge_solve(text):
    v = ints(text)
    n = v[0]
    a = v[1:1 + n]
    m = v[1 + n]
    b = v[2 + n:2 + n + m]
    return "".join(f"{x}\n" for x in sorted(a + b))


def merge_gen(rng):
    def make(n, m, lo=0, hi=100):
        a = sorted(rng.randint(lo, hi) for _ in range(n))
        b = sorted(rng.randint(lo, hi) for _ in range(m))
        return lines_of(n, *a, m, *b)
    return [("small", "n=3 m=4", lines_of(3, 1, 3, 5, 4, 2, 3, 3, 6)),
            ("dup", "大量重复", make(10, 10, 0, 3)),
            ("onesided", "一个数组全部更小", lines_of(3, 1, 2, 3, 3, 4, 5, 6)),
            ("mid", "n=30 m=20", make(30, 20)),
            ("max", "n=100 m=100", make(100, 100, -1000, 1000))]


def elim_solve(text):
    n = ints(text)[0]
    head, step, left, rest = 1, 1, True, n
    while rest > 1:
        if left or rest % 2 == 1:
            head += step
        rest //= 2
        step *= 2
        left = not left
    return str(head) + "\n"


def elim_gen(rng):
    return [(f"n{n}", f"n = {n}", f"{n}\n") for n in (1, 2, 9, 100, 1024, rng.randint(10 ** 5, 10 ** 8), 10 ** 9)]


def minmod_solve(text):
    b, m, n = ints(text)[:3]
    return str(0 if n - m + 1 >= b or m // b != n // b else m % b) + "\n"


def minmod_gen(rng):
    cases = [("same", "m=n", "7\n10\n10\n"),
             ("cross", "区间跨过 b 的倍数", "5\n8\n11\n"),
             ("inside", "区间在两个倍数之间", "10\n21\n29\n"),
             ("b1", "b=1", "1\n5\n9\n")]
    for i in range(4):
        b = rng.randint(2, 10 ** 6)
        m = rng.randint(0, 10 ** 8)
        n = m + rng.randint(0, 2 * b)
        cases.append((f"rand{i + 1}", "随机", lines_of(b, m, n)))
    return cases


C_HANOI = """#include <stdio.h>
void move(int id, char from, char to) {
    printf("move disk %d from %c to %c\\n", id, from, to);
}
void hanoi(int base, char from, char via, char to) {
    if (base == 0) {
        move(base, from, via);
        move(base, via, to);
        return;
    }
    hanoi(base - 1, from, via, to);
    move(base, from, via);
    hanoi(base - 1, to, via, from);
    move(base, via, to);
    hanoi(base - 1, from, via, to);
}
int main() {
    int n;
    scanf("%d", &n);
    hanoi(n, 'A', 'B', 'C');
    return 0;
}"""

PROBLEMS = [
    dict(id="L01", name="calculate", title="字符统计", group="practice", source="课下 P2_L1_calculate（1202-35）",
         steps=100000, compare="lines", solve=calculate_solve, gen=calculate_gen,
         description="读入 n 个小写字母，统计每个字母出现的次数，按字母第一次出现的顺序输出。",
         io="输入：第一行 n（n ≤ 100），之后 n 行每行一个小写字母。\n输出：若干行，每行“字母 空格 次数”，没出现过的字母不输出。",
         sample=("5\na\nb\na\nb\nc\n", "a 2\nb 2\nc 1\n"),
         other="读字符可以用 syscall 12；注意它也会读到换行符，需要跳过。用 li $v0,10 / syscall 结束程序。"),
    dict(id="L02", name="add", title="矩阵转置相加", group="practice", source="课下 P2_L2_add（1202-52）",
         steps=100000, compare="lines", solve=add_solve, gen=add_gen,
         description="读入两个 n 行 m 列的矩阵，输出它们转置之后相加的结果（m 行 n 列）。",
         io="输入：n、m（0 < n, m ≤ 8），然后按行依次给出第一个矩阵的 n×m 个元素、第二个矩阵的 n×m 个元素，每行一个整数。\n输出：先输出提示语 The result is:，然后 m 行，每行 n 个数，用空格隔开，行末没有空格。",
         sample=(lines_of(2, 3, 1, 2, 3, 4, 5, 6, 1, 1, 1, 1, 1, 1), "The result is:\n2 5\n3 6\n4 7"),
         other="原题截图没截到样例输出，提示语的位置不确定。评测时提示语可有可无、可以单独一行也可以和第一行连在一起，其余逐行比较。指令条数上限 100,000。"),
    dict(id="L03", name="full2", title="倒序全排列", group="practice", source="课下 P2_L2_full2（1202-53）",
         steps=500000, compare="lines", solve=full2_solve, gen=full2_gen,
         description="把 1~n 的全排列按字典序从大到小输出。",
         io="输入：一个整数 n（0 < n ≤ 7）。\n输出：每行一个排列，数字之间用空格隔开（行末空格不影响）。",
         sample=("3\n", "3 2 1\n3 1 2\n2 3 1\n2 1 3\n1 3 2\n1 2 3\n"),
         other="步数限制 500,000。"),
    dict(id="L04", name="sum", title="阶乘连加", group="practice", source="课下 P2_L1_sum（1202-329）",
         steps=200000, compare="lines", solve=sum_solve, gen=sum_gen,
         description="计算 1! + 2! + … + n!，输出结果的低 32 位，按无符号数输出。",
         io="输入：一个整数 n（0 < n < 100）。\n输出：一个无符号十进制数（syscall 36）。",
         sample=("5\n", "153"),
         other="截图没给步数限制，这里按 200,000 步评测。乘法溢出时只保留低 32 位（mul 或 multu+mflo）。"),
    dict(id="L05", name="hanoi", title="单步汉诺塔", group="practice", source="课下 P2_L1_hanoi（1202-330）",
         steps=5000000, compare="lines", solve=hanoi_solve, gen=hanoi_gen,
         description="三根柱子 A、B、C，盘子 0~n 从小到大都在 A 上。每次只能把一个盘子移到相邻的柱子（A 不能直接到 C），大盘不能压小盘。按题目给的 C 程序的顺序输出每一步，要求和它逐行一致。",
         io="输入：一个整数 n（0 < n < 10）。\n输出：每步一行，格式 move disk 编号 from 柱 to 柱。",
         sample=("1\n", "move disk 0 from A to B\nmove disk 0 from B to C\nmove disk 1 from A to B\nmove disk 0 from C to B\nmove disk 0 from B to A\nmove disk 1 from B to C\nmove disk 0 from A to B\nmove disk 0 from B to C\n"),
         other="题目给出的 C 程序（截图底部截断，main 部分按题意补全）：\n\n" + C_HANOI + "\n\nn=9 时有 59,048 步输出。截图没写步数限制，这里按 5,000,000 步评测。"),
    dict(id="L06", name="bsearch", title="二分查找", group="practice", source="课下 P2_L1_bsearch（1202-415）",
         steps=1000000, compare="lines", solve=bsearch_solve, gen=bsearch_gen,
         description="在递增、不重复的数组里用二分查找判断若干个数是否存在。",
         io="输入：第一行 m（m < 1000），接下来 m 行是数组元素（从小到大、不重复）；然后一行 n，接下来 n 行每行一个要查询的数。\n输出：每个查询一行，存在输出 1，不存在输出 0。",
         sample=(lines_of(5, 1, 3, 5, 7, 9, 4, 3, 4, 9, 10), "1\n0\n1\n0\n"),
         other="截图没截到输出格式和步数限制，这里按每个查询一行、1,000,000 步评测。"),
    dict(id="L07", name="flower", title="水仙花数", group="practice", source="课下 P2_L1_flower（1202-416）",
         steps=200000, compare="lines", solve=flower_solve, gen=flower_gen,
         description="从小到大输出区间 [m, n) 内的所有水仙花数（三位数，各位数字立方和等于它本身）。",
         io="输入：第一行 m，第二行 n（100 ≤ m < n ≤ 999）。\n输出：每个水仙花数一行。",
         sample=("100\n160\n", "153\n"),
         other="截图没截到样例输出，这里按每个数一行评测。步数限制 200,000。"),
    dict(id="L08", name="josef", title="约瑟夫环", group="practice", source="课下 P2_L1_josef（1202-419）",
         steps=200000, compare="lines", solve=josef_solve, gen=josef_gen,
         description="编号 1~n 的 n 个人围成一圈，从第一个人开始报数，报到 m 的人出列，下一个人重新从 1 报数，直到所有人出列。输出出列顺序。",
         io="输入：第一行 n（n ≤ 100），第二行 m（int 范围内的正整数）。\n输出：每个出列的人的编号一行。",
         sample=("15\n4\n", "4\n8\n12\n1\n6\n11\n2\n9\n15\n10\n5\n3\n7\n14\n13\n"),
         other="m 可能非常大，一个一个数会超步数，要先对剩余人数取模。截图没截到样例输出，这里按每个编号一行评测。步数限制 200,000。"),

    dict(id="Q01", name="perimeter", title="岛屿周长", group="past", source="2026 P2 课上 T1（博客回忆）",
         steps=1000000, compare="tokens", solve=island_solve, gen=island_gen,
         description="n×m 的网格里 1 是陆地、0 是水。每个陆地格子的四条边中，另一侧是水或在网格外的边计入周长，求所有陆地的总周长。被陆地围住的水也算。",
         io="输入：n、m，然后按行给出 n×m 个 0/1，每行一个数。\n输出：一个整数。",
         sample=(lines_of(3, 3, 1, 1, 1, 1, 0, 1, 1, 1, 1), "16"),
         other="输入输出格式根据博客作者的代码推断，评测只比较空白分隔的内容。数据范围按 n, m ≤ 20，步数按 1,000,000 评测。"),
    dict(id="Q02", name="postorder", title="先序中序求后序", group="past", source="2026 P2 课上 T2（博客回忆）",
         steps=1000000, compare="tokens", solve=tree_solve, gen=tree_gen,
         description="给出一棵二叉树的先序和中序遍历序列（结点值互不相同），输出后序遍历。",
         io="输入：n，然后 n 个先序序列的值，再 n 个中序序列的值，每行一个。\n输出：后序序列，每个值一行。",
         sample=(lines_of(5, 1, 2, 4, 5, 3, 4, 2, 5, 1, 3), "4\n5\n2\n3\n1\n"),
         other="参考 C 程序的思路：build(先序区间, 中序区间) 取先序第一个为根，在中序里线性查找根的位置，递归左子树、右子树，最后输出根。递归时记得把 $ra 和要用的参数压栈。数据范围按 n ≤ 200（参考代码数组开 205），步数按 1,000,000 评测。"),
    dict(id="Q03", name="kpalindrome", title="k 回文", group="past", source="2026 P2 课上 T3（博客回忆）",
         steps=1000000, compare="tokens", solve=kpal_solve, gen=kpal_gen,
         description="把数组按下标模 k 分成 k 组（下标 r, r+k, r+2k, … 为第 r 组），每组删去最少的数使剩下的序列是回文，输出所有组删除个数之和。",
         io="输入：n，然后 n 个数，最后 k，每行一个。\n输出：一个整数。",
         sample=(lines_of(6, 1, 2, 3, 1, 3, 2, 2), "1\n"),
         other="参考 C 程序用区间 DP：长度从 2 递增，两端相等取 dp[i+1][j-1]，否则取 1 + min(dp[i+1][j], dp[i][j-1])。数据范围按 n ≤ 30，步数按 1,000,000 评测。"),
    dict(id="Q04", name="split", title="分解求和", group="past", source="2021 P2 课上 T2（游记回忆）",
         steps=1000000, compare="lines", solve=split_solve, gen=split_gen,
         description="按字典序输出正整数 n 的所有加法拆分（至少两项，加数不减，交换顺序算同一种）。",
         io="输入：一个整数 n（0 < n < 19）。\n输出：每种拆分一行，形如 1+1+3。",
         sample=("5\n", "1+1+1+1+1\n1+1+1+2\n1+1+3\n1+2+2\n1+4\n2+3\n"),
         other="游记作者第一次提交超了步数。原题步数限制未知，这里按 1,000,000 评测。"),
    dict(id="Q05", name="sort2", title="双关键字排序", group="past", source="2021 P2 课上 T3（游记回忆）",
         steps=1000000, compare="lines", solve=sort2_solve, gen=sort2_gen,
         description="n 组数据 (a, b)，先按 a 从小到大排序，a 相同再按 b 从小到大。题面给了冒泡排序的 C 代码。",
         io="输入：第一行 n，接下来 2n 行依次是 a1, b1, a2, b2, …, an, bn。\n输出：n 行，每行 a 和 b，用空格隔开。",
         sample=(lines_of(3, 2, 1, 1, 5, 1, 3), "1 3\n1 5\n2 1\n"),
         other="数据范围按 n ≤ 100，步数按 1,000,000 评测。"),
    dict(id="Q06", name="merorder", title="有序数组合并", group="past", source="2023 P2 课上 T1 P2_L2_merorder_2023（博客回忆）",
         steps=1000000, compare="tokens", solve=merge_solve, gen=merge_gen,
         description="给两个非递减数组，合并成一个非递减数组输出。",
         io="输入：n，然后 n 个数；m，然后 m 个数，每行一个。\n输出：合并后的数组。",
         sample=(lines_of(3, 1, 3, 5, 4, 2, 3, 3, 6), "1\n2\n3\n3\n3\n5\n6\n"),
         other="博客没写输入输出格式，这里是推断的，评测只比较空白分隔的内容。"),
    dict(id="Q07", name="elimination", title="消除游戏", group="past", source="2023 P2 课上 T3（LeetCode 390）",
         steps=1000000, compare="tokens", solve=elim_solve, gen=elim_gen,
         description="1~n 排成一行。先从左到右，删掉第一个数，然后每隔一个删一个；再从右到左做同样的事；左右交替，直到剩下一个数。输出这个数。",
         io="输入：一个整数 n（n ≤ 10^9）。\n输出：最后剩下的数。",
         sample=("9\n", "6\n"),
         other="n 很大，不能真的模拟删除，要找规律（每轮记录队首和步长）。博客没写输入输出格式，这里是推断的。"),
    dict(id="Q08", name="minmod", title="最小余数", group="past", source="2024 P2 课上 T1（博客回忆）",
         steps=200000, compare="tokens", solve=minmod_solve, gen=minmod_gen,
         description="已知 b、m、n，在 [m, n] 中找一个整数 a 使 a % b 最小，输出这个最小的余数。",
         io="输入：b、m、n，每行一个（b > 0，0 ≤ m ≤ n）。\n输出：最小的 a % b。",
         sample=("5\n8\n11\n", "0\n"),
         other="区间里有 b 的倍数时答案是 0，否则是 m % b。博客没写输入格式，这里按 b、m、n 的顺序推断。"),
]

BY_ID = {p["id"]: p for p in PROBLEMS}
