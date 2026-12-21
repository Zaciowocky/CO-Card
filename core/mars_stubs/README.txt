只用于编译 CO Card 生成的新指令 .class 的 MARS 接口桩：只有声明，没有实现。
方法签名与课程 MARS 4.5 一致（用 javap 核对过），编译出的 class 在真正的 MARS 里运行时调用的是 MARS 自己的实现。
这些类不会被打包进生成的 .class。
