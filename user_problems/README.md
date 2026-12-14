# 我的题库

把新指令题放在这里，每道题一个 `.py` 文件，评测机启动后会自动出现在对应阶段题库的“我的题库”分组里，测试点自动生成。

最简单的做法：在网页“自定义测试”页写好新指令声明，点“保存到题库”。也可以手写：

```python
STAGE = "P6"
TITLE = "clz：前导零计数"
DESCRIPTION = """从 rs 的最高位开始统计连续的零，写入 rd。全零时为 32。"""

@instr("clz rd, rs", "000000 rs 00000 rd 00000 110011")
def clz_(cpu, rd, rs):
    cpu.set_reg(rd, clz(R[rs]))
```

同学之间可以直接互相拷贝这些文件。

更多写法（手写定向测试 `TESTS`、`NOTE`、`imm_label`、延迟槽取消）见 `problem_pack/README.md`；那里的题可以当范例抄。
