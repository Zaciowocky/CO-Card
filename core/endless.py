"""无尽模式：编译一次 CPU，然后不停地出新程序、和参考模型对拍。

每一关 = 一个随机生成的程序（随机指令流 / 冒险矩阵抽样 / 新指令题）。
挑战模式：第一次出错就停下并自动缩短；耐力模式：跑满目标关数或时间，错误按“同一个 bug”去重。
关卡的种子 = 会话种子 × 100000 + 关数，可以复现。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, FIRST_COMPLETED, wait
import json
from pathlib import Path
import random
import shutil
import tempfile
import threading
import time

from . import toolchain, custom, randgen, hazard, instgen, diagnose, shrink as shrink_mod
from .sources import prepare_sources
from .wave import TB

HARD_LIMIT_SECONDS = 24 * 3600
FAIL_STREAK_STOP = 20
KEEP_CASES_PER_BUG = 3
RUN_TIMEOUT = 30

POOL_NAMES = {"random": "随机指令流", "hazard": "冒险矩阵", "instr": "新指令"}

# 底注（Ante）= 小盲注 15 关 + 大盲注 15 关 + Boss 盲注 20 关
BLINDS = [("small", "小盲注", 15), ("big", "大盲注", 15), ("boss", "Boss 盲注", 20)]
ANTE_SIZE = sum(b[2] for b in BLINDS)
# 赌注（起始难度）决定三个盲注各用什么难度
STAKES = {"easy": ("easy", "easy", "normal"), "normal": ("easy", "normal", "hard"), "hard": ("normal", "hard", "hard")}
BOSSES = [
    dict(key="narrow", name="独木桥", desc="只用 $1–$3 三个寄存器，几乎每条指令都和前一条相关", mods=dict(regs=[1, 2, 3], dense=0.85)),
    dict(key="loaduse", name="饥饿的读", desc="load 后马上使用、刚算出的地址马上当基址，这类片段多 4 倍", mods=dict(weights=dict(loaduse=4, addr=3))),
    dict(key="maze", name="迷宫", desc="分支、jal、jr 多 3 倍，比较数常常是上一条刚算出来的", mods=dict(weights=dict(branch=3, jal=3, jr=3))),
    dict(key="mdu", name="长除法", desc="乘除与 HI/LO 读写多 4 倍，考验 Busy 阻塞和 HI/LO 转发", mods=dict(weights=dict(mdu=4, hilo=3)), stages=("P6", "P7")),
    dict(key="exc", name="雷区", desc="四分之一的片段会故意触发异常：syscall、溢出、未对齐、越界、未知指令", mods=dict(exc=0.25), stages=("P7",)),
    dict(key="long", name="马拉松", desc="每关程序长度翻倍", mods=dict(scale=2.0)),
    dict(key="matrix", name="矩阵", desc="全部是冒险矩阵，每关 40 组“生产者 → 消费者”", pool="hazard", stages=("P5", "P6", "P7")),
    dict(key="instr", name="新指令之夜", desc="全部是你选的新指令题", pool="instr"),
]


class Session:
    def __init__(self, sid, stage, source, mode="endurance", target=1000, minutes=10, pools=("random",),
                 level="normal", seed=None, instr=None, workers=None, folder=None):
        """instr: [{key, title, customs}] —— 新指令题的声明文本。"""
        self.id = sid
        self.stage = stage
        self.source = source
        self.mode = mode if mode in ("challenge", "endurance") else "endurance"
        self.target = max(0, int(target or 0))
        self.minutes = max(0.0, float(minutes or 0))
        self.level = level if level in randgen.LEVELS else "normal"
        self.seed = int(seed) if seed not in (None, "") else random.randrange(1, 99999)
        self.instr = list(instr or [])
        pools = [p for p in pools if p in POOL_NAMES]
        if stage == "P4":
            pools = [p for p in pools if p != "hazard"]
        if not self.instr:
            pools = [p for p in pools if p != "instr"]
        self.pools = pools or ["random"]
        self.workers = workers or max(1, toolchain.worker_count("icarus"))
        self.folder = Path(folder or tempfile.mkdtemp(prefix="endless_", dir=str(toolchain.ascii_work_root())))
        self.lock = threading.RLock()
        self.resume = threading.Event()
        self.resume.set()
        self.stop_flag = False
        self.state = "compiling"          # compiling / running / paused / finished / error
        self.reason = ""
        self.message = ""
        self.played = 0                   # 已出结果的关数
        self.passed = 0
        self.failed = 0
        self.streak = 0
        self.best_streak = 0
        self.fail_streak = 0
        self.tiles = []                   # 最近的关卡结果（给网页画格子）
        self.bugs = {}                    # 签名 -> bug
        self.by_pool = {p: [0, 0] for p in set(self.pools) | {"random"}}
        self.started = time.time()
        self.active = 0.0                 # 不含暂停的运行秒数
        self.last_tick = None
        self.next_round = 1
        self.build = None
        self.compile_info = None
        self.first_bug = None
        self._instr_cache = {}
        self._customs_cache = {}
        self.module = custom.stage_module(stage)
        self.on_finish = None
        self.score = 0
        self.last_hand = None
        self.best_hand = None
        self.events = []
        self.event_seq = 0
        self.blind_done = {}

    # ------------------------------------------------------------ 状态
    def elapsed(self):
        with self.lock:
            extra = time.time() - self.last_tick if self.last_tick else 0
            return self.active + extra

    def _tick(self, running):
        with self.lock:
            now = time.time()
            if self.last_tick:
                self.active += now - self.last_tick
            self.last_tick = now if running else None

    def control(self, action):
        with self.lock:
            if self.state in ("finished", "error"):
                return
            if action == "pause" and self.state == "running":
                self.resume.clear()
                self.state = "paused"
                self._tick(False)
            elif action == "resume" and self.state == "paused":
                self.state = "running"
                self._tick(True)
                self.resume.set()
            elif action == "stop":
                self.stop_flag = True
                self.reason = self.reason or "你手动结束了这一局"
                self.resume.set()

    def snapshot(self):
        with self.lock:
            el = self.elapsed()
            rate = self.played / el if el > 1 else 0
            bugs = sorted(self.bugs.values(), key=lambda b: b["first_round"])
            return dict(
                id=self.id, stage=self.stage, mode=self.mode, target=self.target, minutes=self.minutes,
                level=self.level, level_name={"easy": "低赌注", "normal": "标准赌注", "hard": "高赌注"}[self.level], seed=self.seed,
                pools=[dict(key=p, name=POOL_NAMES[p], played=self.by_pool[p][0], failed=self.by_pool[p][1])
                       for p in self.by_pool if p in self.pools or self.by_pool[p][0]],
                instr=[dict(key=i["key"], title=i.get("title", i["key"])) for i in self.instr],
                state=self.state, reason=self.reason, message=self.message,
                played=self.played, passed=self.passed, failed=self.failed, streak=self.streak,
                best_streak=self.best_streak, elapsed=round(el, 1), rate=round(rate, 2),
                tiles=self.tiles[-400:], workers=self.workers, compile=self.compile_info,
                bugs=[{k: v for k, v in b.items() if not k.startswith("_")} for b in bugs],
                first_bug=self.first_bug, started=self.started,
                score=self.score, last_hand=self.last_hand, best_hand=self.best_hand, events=self.events[-30:], **self._where())

    def _where(self):
        n = self.played + (0 if self.state in ("finished", "error") and self.played else 1)
        if self.target:
            n = min(n, self.target)
        ante, bi, k, size = self.position(n)
        return dict(ante=ante, blind=bi, blind_key=BLINDS[bi][0], blind_name=BLINDS[bi][1], blind_pos=k, blind_size=size,
                    ante_size=ANTE_SIZE, boss=self.boss_info(ante), next_boss=self.boss_info(ante + 1),
                    blind_levels=[randgen.LEVELS[x]["name"] for x in STAKES[self.level]],
                    antes_target=(self.target + ANTE_SIZE - 1) // ANTE_SIZE if self.target else 0)

    # ------------------------------------------------------------ 出题
    def _customs(self, text):
        if text not in self._customs_cache:
            self._customs_cache[text] = custom.parse_customs(text)
        return self._customs_cache[text]

    @staticmethod
    def position(n):
        """第 n 关 → (底注, 盲注下标, 盲注内第几关, 盲注关数)。"""
        ante, k = (n - 1) // ANTE_SIZE + 1, (n - 1) % ANTE_SIZE
        for i, (_, _, size) in enumerate(BLINDS):
            if k < size:
                return ante, i, k + 1, size
            k -= size
        return ante, 2, BLINDS[2][2], BLINDS[2][2]

    def boss_of(self, ante):
        ok = [b for b in BOSSES if self.stage in b.get("stages", (self.stage,))
              and (b.get("pool") is None or b["pool"] in self.pools)]
        rng = random.Random(self.seed * 7919 + ante)
        # 前两个底注不出太狠的 Boss
        if ante <= 2:
            ok = [b for b in ok if b["key"] not in ("narrow", "exc", "long")] or ok
        return rng.choice(ok)

    def boss_info(self, ante):
        b = self.boss_of(ante)
        return dict(key=b["key"], name=b["name"], desc=b["desc"])

    def make_program(self, n):
        rng = random.Random(self.seed * 100000 + n)
        ante, bi, _, _ = self.position(n)
        level = STAKES[self.level][bi]
        grow = min(1 + 0.08 * (ante - 1), 2.0)
        mods = dict(scale=grow)
        pool = rng.choice(self.pools)
        if bi == 2:
            boss = self.boss_of(ante)
            pool = boss.get("pool") or "random"      # 带限制的 Boss 用随机指令流出题
            mods = dict(boss.get("mods", {}))
            mods["scale"] = mods.get("scale", 1.0) * grow
        seed = self.seed * 100000 + n
        if pool == "hazard":
            spec = hazard.STAGE_SET[self.stage]
            combos = [(p, c, d) for p in spec["producers"] for c in spec["consumers"] for d in range(4)]
            k = {"easy": 6, "normal": 14, "hard": 30}[level]
            if bi == 2 and self.boss_of(ante)["key"] == "matrix":
                k = 40
            k = min(len(combos), int(k * grow))
            g = hazard.Gen(self.stage, seed)
            g.init()
            for p, c, d in rng.sample(combos, k):
                g.lines.append(f"# {p} -> {c}，距离 {d}")
                g.case(p, c, d)
            return pool, f"冒险矩阵抽样（{k} 组）", "\n".join(g.lines) + "\n", ""
        if pool == "instr":
            item = rng.choice(self.instr)
            bucket = (item["key"], seed // 24)
            with self.lock:
                cached = self._instr_cache.get(bucket)
            if cached is None:
                cs = self._customs(item["customs"])
                programs, _ = instgen.generate(self.stage, cs, None, seed // 24, points=24)
                cached = programs
                with self.lock:
                    self._instr_cache[bucket] = cached
                    if len(self._instr_cache) > 64:
                        self._instr_cache.pop(next(iter(self._instr_cache)))
            name, asm = cached[seed % len(cached)]
            return pool, f"{item.get('title', item['key'])} · {name}", asm, item["customs"]
        name, asm = randgen.generate(self.stage, seed, level, mods)
        return pool, f"随机指令流（{randgen.LEVELS[level]['name']}）", asm, ""

    # ------------------------------------------------------------ 判定
    def evaluate(self, case, output, rc, timed_out):
        if timed_out:
            return dict(status="TLE", message="仿真超时（墙钟）")
        if self.stage == "P7":
            return self.module.evaluate(case["spec"], case["expected"], output, rc)
        return self.module.evaluate(case["expected_lines"], output, rc, timed_out)

    def play(self, n, slot):
        pool, title, asm, customs_text = self.make_program(n)
        cs = self._customs(customs_text)
        program = custom.program_from_asm(self.stage, asm, cs)
        folder = self.folder / "rounds" / f"r{n:06d}"
        case, info, listing = custom.build_case(self.stage, program, cs, folder, f"R{n}", title)
        t0 = time.time()
        output, rc, timed_out = self.build.run(case["code"], case["plusargs"], RUN_TIMEOUT, slot)
        result = self.evaluate(case, output, rc, timed_out)
        result["ms"] = int((time.time() - t0) * 1000)
        if result.get("status") != "AC":
            diagnose.enrich(self.stage, result, case, output, listing)
        return dict(n=n, pool=pool, title=title, asm=asm, customs=customs_text, case=case, listing=listing,
                    result=result, folder=folder, steps=info.get("steps", 0))

    def record(self, item):
        res = item["result"]
        ok = res.get("status") == "AC"
        with self.lock:
            self.played += 1
            self.by_pool[item["pool"]][0] += 1
            ante, bi, _, size = self.position(item["n"])
            self.tiles.append([item["n"], res.get("status"), item["pool"], bi])
            if len(self.tiles) > 2000:
                del self.tiles[:1000]
            key = (ante, bi)
            self.blind_done[key] = self.blind_done.get(key, 0) + 1
            if self.blind_done[key] == size:
                self.event("blind_clear", ante=ante, blind=bi, name=BLINDS[bi][1])
                if bi == 2:
                    self.event("ante_up", ante=ante + 1, boss=self.boss_info(ante + 1))
            if ok:
                self.passed += 1
                self.streak += 1
                self.best_streak = max(self.best_streak, self.streak)
                self.fail_streak = 0
                chips = int(item.get("steps") or 0)
                mult = 1 + self.streak // 10
                self.score += chips * mult
                self.last_hand = dict(n=item["n"], chips=chips, mult=mult, gain=chips * mult)
                if not self.best_hand or self.last_hand["gain"] > self.best_hand["gain"]:
                    self.best_hand = dict(self.last_hand)
                if self.streak in (50, 100, 200, 500, 1000):
                    self.event("streak", streak=self.streak)
                shutil.rmtree(item["folder"], ignore_errors=True)
                return
            self.last_hand = dict(n=item["n"], chips=0, mult=0, gain=0, fail=True)
            self.failed += 1
            self.by_pool[item["pool"]][1] += 1
            self.streak = 0
            self.fail_streak += 1
            sig = shrink_mod.signature(res, item["listing"])
            key = f"{sig[0]}|{sig[1]}"
            self.event("fail", n=item["n"], status=res.get("status"))
            bug = self.bugs.get(key)
            if bug is None:
                bug = dict(key=key, id=f"B{len(self.bugs) + 1}", status=res.get("status"), what=str(sig[1]),
                           first_round=item["n"], count=0, rounds=[], pool=item["pool"], title=item["title"],
                           seed=self.seed * 100000 + item["n"], result=res, shrink=None, _cases={})
                self.bugs[key] = bug
                self.event("bug", bug=bug["id"], what=bug["what"], status=bug["status"])
                if self.first_bug is None:
                    self.first_bug = key
            bug["count"] += 1
            if len(bug["_cases"]) < KEEP_CASES_PER_BUG:
                bug["rounds"].append(item["n"])
                bug["_cases"][item["n"]] = dict(case=item["case"], asm=item["asm"], customs=item["customs"])
            else:
                shutil.rmtree(item["folder"], ignore_errors=True)

    def event(self, kind, **kw):
        self.event_seq += 1
        self.events.append(dict(seq=self.event_seq, type=kind, **kw))
        if len(self.events) > 60:
            del self.events[:20]

    # ------------------------------------------------------------ 主循环
    def stop_reason(self):
        if self.stop_flag:
            return self.reason or "已结束"
        if self.mode == "challenge" and self.failed:
            return "挑战失败：第 %d 关出错了" % min(b["first_round"] for b in self.bugs.values())
        if self.target and self.played >= self.target:
            return f"完成目标：{self.target} 关"
        if self.minutes and self.elapsed() >= self.minutes * 60:
            return f"到达时间上限：{self.minutes:g} 分钟"
        if self.elapsed() >= HARD_LIMIT_SECONDS:
            return "单局最长 24 小时，已自动结束"
        if self.fail_streak >= FAIL_STREAK_STOP:
            return f"连续 {FAIL_STREAK_STOP} 关都出错，CPU 可能有基础性问题，先修好再来"
        return None

    def compile(self):
        work = self.folder / "build"
        work.mkdir(parents=True, exist_ok=True)
        src = work / "src"
        src.mkdir(exist_ok=True)
        units, ignored = prepare_sources(self.stage, self.source, src)
        tb, top = TB[self.stage]
        if self.stage == "P4" and hasattr(self.module, "tb_factory"):
            tb, top = self.module.tb_factory(units, work) or (tb, top)
        build = toolchain.compile_design("icarus", work, src, units, tb, top)
        self.compile_info = dict(ok=build.ok, diagnostics=build.diagnostics[-3000:] if not build.ok else "",
                                 ignored=ignored)
        return build

    def run(self):
        try:
            self.build = self.compile()
            if not self.build.ok:
                with self.lock:
                    self.state = "error"
                    self.reason = "编译失败"
                    self.message = "CPU 编译没通过，先去“题库评测”或“ISE 兼容检查”看具体报错。"
                return
            with self.lock:
                self.state = "running"
            self._tick(True)
            slots = list(range(self.workers))
            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                running = {}
                while True:
                    reason = self.stop_reason()
                    if reason is None and self.state == "paused":
                        if not running:
                            self.resume.wait(1.0)
                            continue
                    while reason is None and slots and self.state == "running" and (
                            not self.target or self.next_round <= self.target):
                        n = self.next_round
                        self.next_round += 1
                        slot = slots.pop()
                        running[pool.submit(self.play, n, slot)] = (n, slot)
                    if not running:
                        if reason is None and self.target and self.next_round > self.target:
                            reason = f"完成目标：{self.target} 关"
                        if reason is not None:
                            break
                        continue
                    done, _ = wait(list(running), timeout=1.0, return_when=FIRST_COMPLETED)
                    for fut in done:
                        n, slot = running.pop(fut)
                        slots.append(slot)
                        try:
                            item = fut.result()
                        except Exception as error:      # 出题本身失败（极少见），跳过这一关
                            with self.lock:
                                self.message = f"第 {n} 关出题失败，已跳过：{error}"
                            continue
                        self.record(item)
                    if reason is not None and self.stop_flag:
                        # 手动结束：不再等正在跑的关
                        for fut in running:
                            fut.cancel()
                        break
                    if self.mode == "challenge" and self.failed:
                        # 挑战模式出错后，正在跑的几关也收完再结束
                        for fut in list(running):
                            try:
                                self.record(fut.result())
                            except Exception:
                                pass
                        running.clear()
            self._tick(False)
            with self.lock:
                self.reason = self.stop_reason() or self.reason or "已结束"
                self.state = "finished"
        except Exception as error:
            self._tick(False)
            with self.lock:
                self.state = "error"
                self.reason = "出错"
                self.message = str(error)
        finally:
            if self.on_finish:
                try:
                    self.on_finish(self)
                except Exception:
                    pass
            self.save_summary()

    def save_summary(self):
        try:
            data = self.snapshot()
            (self.folder / "summary.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    # ------------------------------------------------------------ 给缩短 / 导出用
    def bug_case(self, key, n=None):
        with self.lock:
            bug = self.bugs.get(key)
            if not bug or not bug["_cases"]:
                raise ValueError("这个 bug 的程序没有保存")
            n = int(n) if n is not None else min(bug["_cases"])
            return bug, n, bug["_cases"][n]
