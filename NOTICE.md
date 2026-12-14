# 第三方组件与课程资料说明

CO Card 基于 [cqy20070511/BUAA-CO_P3-P7-local_judge](https://github.com/cqy20070511/BUAA-CO_P3-P7-local_judge)（MIT）开发，保留了原项目的版权声明（见 `LICENSE`）。题库、P3/P4 判题、测试点数据和随包 Icarus WebAssembly 均来自原项目。

本仓库的 MIT 许可（见 `LICENSE`）只覆盖原创的网页、服务端、评测引擎和文档。以下内容来自第三方或课程资料，版权归原权利人，再分发时请遵守各自许可。

## 运行库

| 组件 | 位置 | 许可 / 说明 |
|---|---|---|
| Icarus Verilog WebAssembly | `runtime/wasm/` | GPL-2.0；源码与接口见 [steveicarus/iverilog](https://github.com/steveicarus/iverilog)，分发信息见 `runtime/README.md` |
| Logisim 2.7.1 | `p3/lib/logisim-2.7.1.jar` | GPL-2.0；[Logisim](https://sourceforge.net/projects/circuit/) |
| MARS 4.5 | `p3/lib/Mars4_5.jar` | MIT；[MARS](https://github.com/dpetersanderson/MARS) |
| P3 判题器 | `p3/practice.jar`、`p3/lib/p3judge.jar` | 由本仓库的 P3 练习包源码构建；源码见 `p3/src/` |
| 许可文本 | `p3/licenses/` | 随 P3 练习包提供 |
| Jersey 10 像素字体 | `assets/fonts/` | SIL Open Font License 1.1，见 `assets/fonts/Jersey10-OFL.txt` |
| Inter 字体 | `assets/fonts/inter-latin-wght-normal.woff2` | SIL OFL 1.1；[rsms/inter](https://github.com/rsms/inter)（经 Fontsource 打包），许可证见 `assets/fonts/Inter-OFL.txt` |
| JetBrains Mono 字体 | `assets/fonts/jetbrains-mono-latin-wght-normal.woff2` | SIL OFL 1.1；[JetBrains/JetBrainsMono](https://github.com/JetBrains/JetBrainsMono)，许可证见 `assets/fonts/JetBrainsMono-OFL.txt` |
| Lucide 图标 | `index.html`、`assets/ui.js` 中的内联 SVG | ISC；[lucide-icons/lucide](https://github.com/lucide-icons/lucide) |
| Python（仅免安装版） | `runtime/python/` | Python Software Foundation License；来自 [python-build-standalone](https://github.com/astral-sh/python-build-standalone) |
| Node.js（仅免安装版） | `runtime/node/` | MIT；[nodejs/node](https://github.com/nodejs/node) |

Card Mode 的视觉风格致敬游戏《小丑牌》（Balatro），但没有使用该游戏的任何美术、字体、音频或代码；背景着色器、像素火焰、音效和背景音乐均为本项目原创（浏览器实时合成）。

## 课程题面与测试数据

- P3 / P4 的题面、题目册和测试点来自本地整理的北航「计算机组成原理」资料与公开博客记录；
- P5 / P6 的题面与测试思路来自 [cqy20070511/BUAA_CO_P5-P6_practice](https://github.com/cqy20070511/BUAA_CO_P5-P6_practice)；
- 题目与测试数据用于个人练习，**不代表官方题面或官方隐藏测试**；
- 课程平台截图、题号、课程名称等归学校/课程组所有，本仓库不主张版权。

## 免责声明

本项目与北航计算机学院及课程组无隶属关系，不是官方评测工具。P3 的 14 道加指令练习、P4 的 14 道练习和 2025 真题整理均按练习规则补齐，编码或边界可能与当年原题不同；请以课程当场上机题面为准。
