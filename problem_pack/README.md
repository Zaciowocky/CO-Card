# 补充往年题（problem_pack）

随 CO Card 一起发布的补充往年题（往届课上回忆、教学补充题）。在网页里和内置往年题放在同一个“往年题”分组，题号接着内置题往下排（P5 从 Q30 起，P6 从 Q28 起），列表里只显示指令名。
每道题一个 `.py` 文件，**只读**；想自己改、自己加题，请放到 `user_problems/`（题号前缀 `U-`），写法完全一样。

## 现有题目

见 `docs/题库总表.md`（运行 `python tools/problem_index.py` 生成）。

## 编码约定

新题的编码不和基础指令、内置题冲突：

| 阶段 | I 型 op | R 型 funct |
|---|---|---|
| P6 补充 | 0x3c–0x3f | 0x2c、0x3c、0x3d |
| P5 补充 | 0x14、0x17–0x1b、0x1d–0x1f | 0x0a；`clo` 用 SPECIAL2（op 0x1c，funct 0x21） |

原考试里的真实编码如果和练习编码不同，写在文件的 `NOTE` 里。加新题后运行 `python tools/problem_index.py --check` 检查冲突。

## 文件格式

```python
STAGE = "P6"
ID = "Q28"                 # 题号，接着往年题往下编，不能和已有题号重复
TITLE = "dhl：…"
DESCRIPTION = """自然语言描述……"""
SOURCE = "来源"
NOTE = "补充说明（可选，如原题编码）"

@instr("dhl rd, rs, rt", "000000 rs rt rd 00000 111101", writes="rd")
def dhl_(cpu, rd, rs, rt):
    ...                       # 参考语义：R[x] 读旧值，cpu.set_reg / set_hilo / load / store / jump / link / annul 写结果

# 可选：手写定向测试，追加在自动生成的 24 个测试点之后
TESTS = [("rt=0 的情况", "ori $1, $0, 5\n...")]
```

在 `user_problems/README.md` 的基础上，这里多了三个扩展：

- `TESTS = [(标题, 汇编), …]`：手写的定向测试。自动生成覆盖不到的分支（例如 `bcl` 的第二条路径）用它补。注意自定义测试里的 `la` 暂不可用，请写 `ori $1, $0, label`。
- `NOTE`：补充说明，显示在题目描述下面。
- `@instr(..., imm_label=True)`：imm 字段是一个代码地址（`jml` 这类），自动测试会把它生成成程序内的合法地址。
- 延迟槽：`cpu.annul()` 取消延迟槽；和 `cpu.jump` 一起用表示“跳转并取消延迟槽”。
