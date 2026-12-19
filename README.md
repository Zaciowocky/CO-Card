# CO Card

**北航「计算机组成原理」P0–P7 本地评测机**，带一个可以“打牌”的无尽模式。

题库评测、ISE 兼容检查、新指令自动出题、随机对拍、自动缩短出错程序、波形与流水线时间线都在同一个本机网页里；打开左下角的 **Card Mode**，整个评测机会变成小丑牌风格的牌桌。

![无尽模式：连胜时筹码和倍率在燃烧](docs/screenshots/card-endless.png)

> CO Card 基于 [cqy20070511/BUAA-CO_P3-P7-local_judge](https://github.com/cqy20070511/BUAA-CO_P3-P7-local_judge) 开发，原版由我的朋友完成（MIT）。题库（138 个题组、2799 个测试点）、P3/P4 判题和随包的 Icarus WebAssembly 都来自原版；CO Card 在此之上重写了评测引擎和网页，增加了下面这些功能。

## 有什么

| | 功能 | 说明 |
|---|---|---|
| 🃏 | **Card Mode** | 左下角一键切换：漩涡背景、测试点变成一张张卡牌、发牌动画、弹字和震动、原创音效与背景音乐。关掉就是简洁的普通界面 |
| ♾️ | **无尽模式** | 编译一次 CPU，然后一关接一关地随机出题、与参考模型对拍。底注 / 小盲注 / 大盲注 / Boss 盲注，Boss 带刁钻限制；挑战模式一错即停，耐力模式跑满 1000 关或 10 分钟 |
| ✂️ | **缩到最小** | 任何出错的测试点一键缩短：反复把指令换成 nop 并重新对拍，几百条指令缩成几条的最小复现 |
| 📈 | **波形 / 流水线时间线** | 重新仿真出错的测试点，按周期显示 F/D/E/M/W 各级在执行哪条指令、哪里阻塞、哪里跑飞，并可挑选任意信号 |
| 💡 | **报错提示** | 首个差异对应到汇编行，显示附近程序，推断可能原因：转发缺失、load-use、延迟槽、跳过写回、PC 传错…… |
| ✨ | **新指令出题** | 只写新指令的编码和几行 Python 语义，自动生成 24 个测试程序（各种冒险距离、寄存器重合、$0/$31、延迟槽、边界值）；“检查质量”给出分支覆盖和变异测试得分，并自动补齐没覆盖到的分支、抓不出的常见写错；可直接加入题库的往年题 / 模拟题 / 我的题库，之后在网页上编辑、删除 |
| 🧩 | **冒险矩阵** | P5/P6/P7：生产者 × 消费者 × 距离 0–3 全组合（P6 共 1024 组），换随机种子就是一套新测试 |
| 🛠️ | **ISE 兼容检查** | 静态规则 + 真实调用 ISE `fuse` + Icarus 告警，找出“Icarus 能过、ISE 报错”的写法和隐式线网等隐患 |
| ✍️ | **自定义测试** | 写汇编或贴 code.txt，参考模型算期望，再对比你的 CPU；支持 P4–P7（含 P7 异常） |
| 🔌 | **P0 / P1 评测** | P0：6 道 Logisim 题，用随包 Logisim 驱动顶层引脚逐步比较（组合、外部时钟、内置时钟的 Mealy 机都能测）；P1：14 道 Verilog 题，按端口自动生成 testbench，用随包 Icarus 逐周期比较，异步复位题会专门打复位脉冲检查是不是真的异步 |
| 🧮 | **P2 汇编评测** | 16 道 MIPS 汇编题（8 道课下练习 + 8 道往年课上题），用随包的 MARS 4.5 按题目的步数上限运行，和 Python 参考答案逐行比较；能区分汇编失败、运行时异常、超步数和答案错误 |
| ⚡ | **并行评测** | 测试点并行仿真，P7 基础 224 点十几秒跑完 |

## 截图

| Card Mode · 题库评测 | Card Mode · 抓到的 bug |
|---|---|
| ![](docs/screenshots/card-judge.png) | ![](docs/screenshots/card-bugs.png) |

| 流水线时间线与波形 | 缩到最小 |
|---|---|
| ![](docs/screenshots/wave.png) | ![](docs/screenshots/shrink.png) |

| 新指令自动出题 | 普通模式 · 无尽模式 |
|---|---|
| ![](docs/screenshots/gen.png) | ![](docs/screenshots/endless.png) |

## 快速开始

### 方式一：免安装版（Windows，推荐给同学）

1. 在 [Releases](../../releases) 下载 `CO-Card-portable.zip`（自带 Python 和 Node.js），解压到任意位置。
2. 双击 **`启动CO-Card.cmd`**。第一次启动会自动生成 P5/P6/P7 测试点（十几秒），然后自动打开浏览器。

### 方式二：从源码运行

需要 **Python 3.8+** 和 **Node.js 20+**（Node 用来运行随包的 Icarus WebAssembly）。

```bash
git clone https://github.com/zaciowocky/CO-Card.git
cd CO-Card
python prepare_data.py      # 只需第一次：生成 P5/P6/P7 测试点
python server.py            # 打开 http://127.0.0.1:8770
```

Windows 上也可以直接双击 `启动CO-Card.cmd`，它会自动完成这两步。

只监听 `127.0.0.1`，不联网。端口 8770 被占用时会自动顺延；再次双击时如果 CO Card 已在运行，会直接打开网页。

## 使用说明

### 题库评测

1. 左侧选阶段（P0–P7）和题目，中间是题面、编码格式和参考语义。
2. 提交方式选 **本机路径**（直接读你的工程目录，改完代码不用重新上传）或 **上传文件**（ZIP、.v/.vh，或直接拖入整个工程文件夹）。工程自带的 testbench 会被自动忽略。
3. 点 **提交评测**（`Ctrl+Enter`）。点任意一个测试点，下方显示期望 / 实际、出错位置附近的程序和提示。每道题会保留自己最近一次的评测结果，切到别的题再切回来还在。
4. 出错的测试点可以：
   - **查看波形 / 流水线时间线**：红框是出错指令到达写回的周期；“阻塞”“气泡”“跑飞”都会标出来；
   - **缩到最小**：得到几条指令的最小复现，可以看它的波形、下载 code.txt，或者一键存为自定义测试，修完 CPU 直接重测。

### 中文注释与编码

源码用 **GBK**（ISE、记事本在中文 Windows 下的默认编码）或 UTF-8 都可以，评测时会自动识别并只转换评测用的副本，你的工程文件不会被改动；“ISE 编译检查”则用原始字节编译，和课上 ISE 看到的一致。

推荐用 GBK 写中文注释：课上的 ISE 按 GBK 打开源码，UTF-8 的中文注释会显示成乱码，奇数个字节时还可能吞掉行尾，让下一行代码变成注释。评测机检测到 UTF-8 中文时会在兼容检查里提醒。

### 工具链

- **Icarus（随包）**：免安装，最快，日常调试用。
- **ISE 编译检查 + Icarus**：先用课上同款 ISE 编译（不通过直接判 CE，并列出 ISE 的报错），再用 Icarus 跑点。考前建议用它确认一遍。需要本机装有 ISE 14.7，“工具链与设置”页会自动查找，找不到就填 `ISE_DS` 目录。ISE 对中文路径不稳定，评测时会自动在纯英文的临时目录里编译。

### 无尽模式

编译一次 CPU，然后不停地出新程序和参考模型对拍：

- **挑战模式**：第一次出错就停，并自动缩成最小复现。**耐力模式**：跑满目标关数（默认 1000）或时间上限（默认 10 分钟），错误按“出错指令 + 错误类型”合并成 bug 卡片。
- **关卡结构**：每个底注 = 小盲注 15 关 + 大盲注 15 关 + Boss 盲注 20 关，底注越高程序越长。Boss 会带一条限制：只用 3 个寄存器、load-use 风暴、跳转迷宫、乘除密集、P7 异常雷区、程序翻倍、全冒险矩阵、全新指令题。
- **赌注**（低 / 标准 / 高）决定三个盲注的难度：简单约 40 条指令一关；普通约 100 条、8 个寄存器；困难约 220 条、只用 5 个寄存器，几乎每条都和前一条相关。P7 普通以上会故意触发 syscall、溢出、未对齐、越界、未知指令等异常。
- **题目来源**：随机指令流、冒险矩阵抽样（P5+）、你题库里的新指令题，每关随机抽一种。
- **P7 的随机指令流**会故意制造 syscall、溢出、AdEL/AdES、RI 异常，并注入 1–5 次外部中断（按难度），约三分之一的注入点落在延迟槽里；处理程序区分中断与异常，中断写 `0x7f20` 确认后回到受害指令重新执行。
- **计分**：每关得分 = 执行的指令条数 × 连胜倍率（每连胜 10 关 +1）；Card Mode 下连胜 20 关起筹码框烧蓝火、倍率框烧红火。
- 随时暂停 / 继续 / 结束；离开页面不影响运行。每关的种子都会显示，可以复现。单局最长 24 小时，连续 20 关出错自动停下。

### 新指令出题

左侧 **新指令出题** 页：写声明（可插入 R 型、I 型、条件写回 load、跳转、乘除、存储等模板），右边有完整的语法说明。编码照抄题目册：

```python
@instr("blezalc rs, label", "110000 rs 00000 offset16")
def blezalc(cpu, rs, label):
    if signed(R[rs]) <= 0:
        cpu.link(31)
        cpu.jump(label)

@instr("lwer rt, offset(base)", "111001 base rt offset16", writes="0..30")
def lwer(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset) & ~3, 4)
    cpu.set_reg((word + R[rt]) & 0x1e, word)
```

点 **生成测试点** 后会先给出几组“输入 → 期望”样例，**请先和题目给的例子核对**（语义写错，期望也会跟着错），再用这 24 个测试点评测；**保存到题库** 会写入 `user_problems/`，这些 `.py` 文件可以直接发给同学。

写法速查：`R[rs]` 读寄存器（执行前的值）、`cpu.set_reg(i, v)`、`cpu.hi / cpu.lo / cpu.set_hilo(hi, lo)`、`cpu.load(addr, size, sign=False)`、`cpu.store(addr, size, v)`、`cpu.jump(addr)`、`cpu.link(31)`、`cpu.annul()`、`cpu.exception(code)`（P7）；`bits(x, 31, 16)`、`sext(x, 16)`、`zext`、`cat(a, 16, b, 16)`、`signed`、`u32`、`ones`、`clz`、`ctz`。

### 自定义测试

写汇编（支持 `li / la / move / b / beqz / bnez / nop`，P7 可写 `.ktext 0x4180`，还可以在某条指令前写一行 `.interrupt`：宏观 PC 第一次到达这条指令时注入外部中断，处理程序写 `0x7f20` 确认）或贴 code.txt，程序里用到新指令时在右侧声明。先点 **预览期望** 只跑参考模型，核对后再 **运行** 对比 CPU。

### Card Mode

左下角的开关。打开后左侧只保留“题库评测”和“无尽模式”，整站换成牌桌风格：测试点是卡牌（未出结果时背面朝上，出结果时翻开），评测结束有“全部通过！”弹字与震动。音效和背景音乐只在 Card Mode 下出现，左下角可以分别开关、调音量。系统开启“减少动态效果”时动效自动关闭。

### 熟悉报错：用错误样例练手

可以拿一个能通过全部测试的 CPU，故意改坏一处（去掉某条转发、load-use 不阻塞、sb 字节使能写错、jal 链接地址写成 PC+4……）再提交，观察 CO Card 怎么定位和提示；交给无尽模式的挑战模式，通常几关之内就会抓到并缩成几条指令。（作者本地的 P6 错误样例基于个人课程作业，不随仓库公开。）

## CPU 接口要求

| 阶段 | 要求 |
|---|---|
| P3 | Logisim `.circ` 文件 |
| P4 / P5 | 顶层 `mips(clk, reset)`，CPU 自己 `$readmemh("code.txt")` 并按课程格式打印 |
| P6 | 外置 IM / DM（课程标准端口），CPU 内不要打印、读文件或 `$finish` |
| P7 | 在 P6 基础上加 `interrupt`、`macroscopic_pc`、`m_int_addr / m_int_byteen` |

## 命令行

```bash
python p6/judge.py Q11 D:/co/p6/cpu --backend ise-icarus
python p7/judge.py BASE D:/co/p7/cpu
python p4/judge.py Q11 D:/co/p4/cpu
python p3/judge.py E05 D:/co/p3/CPU.circ
```

`--backend` 可选 `icarus`（默认）或 `ise-icarus`。打包发行版：`python tools/make_release.py dist`（免安装版再加 `--python <Windows Python 目录> --node <node.exe>`）。

## 目录

```text
启动CO-Card.cmd   双击启动（首次自动生成测试点，然后打开浏览器）
server.py         网页服务            prepare_data.py   生成 P5/P6/P7 测试点
core/             工具链、评测引擎、ISE 检查、汇编器、参考模型、冒险矩阵、随机出题、无尽模式、缩短、波形
p3/ … p7/         各阶段的题目、评测 TB、判定规则与测试点
assets/           网页（index.html 在根目录）    runtime/   随包 Icarus WebAssembly
user_problems/    “我的题库”（新指令题）
```

## 致谢与声明

- 原版：[cqy20070511/BUAA-CO_P3-P7-local_judge](https://github.com/cqy20070511/BUAA-CO_P3-P7-local_judge)（MIT），P5/P6 题面与测试思路来自 [cqy20070511/BUAA_CO_P5-P6_practice](https://github.com/cqy20070511/BUAA_CO_P5-P6_practice)。
- 第三方组件（Icarus Verilog、Logisim、MARS、Jersey 10 字体等）的许可见 [NOTICE.md](NOTICE.md)。
- Card Mode 的风格致敬游戏《小丑牌》（Balatro），没有使用该游戏的任何美术、字体、音频或代码。
- 本项目与北航计算机学院及课程组无关，不是官方评测工具；题目与测试点仅供练习，周期限额等是练习标准，不代表官方隐藏测试。
- 许可：MIT（见 [LICENSE](LICENSE)）。
