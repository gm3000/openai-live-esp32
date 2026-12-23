# Alpha 13.0 · MoonBit 离线验证

只比较卡片停留时间。沿用 Alpha 12.0.2 的 Player、游戏状态、LVGL、语音和电机逻辑。常规构建不定义 STACKCHAN_MOON13，无需安装 MoonBit。实验固件仅用于链接分析，不发布、不烧录。

## 重现

在 macOS Apple Silicon 上先按上级文档准备 voice 工程。独立安装官方 MoonBit，工具和标准库均放在 ~/.local/share/stackchan-alpha/moon13，或设置 MOON_HOME。实测 moon 0.1.20261207、moonc v1.0.0-rc2+ca74ebe6d。脚本直接使用该版本的 moonc build-package 和 link-core，升级后需重新检查生成的 ABI 和依赖。

从仓库根目录运行以下命令。host.sh 需要 Node、Playwright 与 Chromium。可设置 PLAYWRIGHT 指向 playwright 模块目录、CHROME 指向 Chrome 可执行文件、CJSON_DIR 指向 cJSON 源码目录。

```sh
bash tools/stackchan_alpha/moon13/host.sh
bash tools/stackchan_alpha/moon13/firmware.sh
```

host.sh 先用原版 C++ Player 生成测试结果，逐个对比 MoonBit C、浏览器实际加载的 ES 模块，再以实验开关运行原版 Alpha 测试。浏览器测试只使用 Playwright 拦截的本地页面和模块。微基准每轮两百万次，通过函数指针调用，含循环开销，无法外推到 Xtensa。

firmware.sh 将已经准备好的私有 voice 工程复制到新目录，先编译基线，再向副本追加 probe.cmake 并重新构建。两份固件、ELF 和日志都可能包含配对信息，必须保留在私有目录。用同一构建路径的两次结果作比较。常规 voice 工程与已烧录镜像不变。

## 边界

panel.mbt 只用整数、布尔值和分支。bridge.mbt 的回调检查确保 C++ 可调用 MoonBit 并返回到 C++。实验开关启用时首次使用前检查回调结果，未通过则沿用 C++。编译器生成的初始化入口引用 MoonBit 运行时，本实验的纯函数不使用运行时状态，依靠链接器裁剪未引用入口。没有伪造运行时函数。禁止直接照搬到字符串、数组、闭包、分配、全局初始化或多线程共享对象。扩展之前须另验初始化、对象所有权、内存分配和线程安全。

## 2026-12-22 结果

ESP-IDF 6.1.0，ESP32-S3，Xtensa GCC 15.2。基线和实验版均在 ~/.local/share/stackchan-alpha/moon13-voice 构建。应用镜像从 3,757,936 增至 3,758,208 字节，增加 272 字节。flash.text 增加 240 字节，flash.rodata 增加 16 字节。dram0.bss 从 47,184 增至 47,200 字节，dram0.data 和 iram0.text 不变。开销包含 C++ 自检和回退路径。分区表一致，原 voice 镜像 SHA256 未变。最终反汇编包含对 sc_panel_ms 和 sc_probe 的调用，后者间接调用 sc_host_check。最终 ELF 未保留 moonbit_ 运行时符号。

Mac ARM64 原生自检通过，启用实验开关的 Alpha 测试通过。10 种卡片、6 个数值和两个等待状态组合共 120 组，与 Chrome 中的 ES 模块结果一致。三轮微基准 C++ 1.76 ns/次，MoonBit C 1.59 至 1.67 ns/次。只用于确认量级，无设备实测时延、动态堆栈或语音并发数据。

## Alpha 13.1–13.5 · 2026-12-23

以下版本沿用隔离构建。上面的 13.0 仅作历史记录。13.5.0 具备真机验证入口，只有用户逐次确认后才可烧录。常规 voice 仍是 12.0.2。重新生成移动端文件用 bash tools/stackchan_alpha/moon13/generate.sh /tmp/moon135，随后将 panel.mjs 复制到 server/mobile/interaction.mjs，运行 host.sh 检查一致性。新增接口还需同步 api.hpp 和 interaction.d.mts。

- 13.1 共用面板超时和倒计时秒数。单调时钟或网页时钟、触摸、暂停状态和计时器存储由宿主管理。
- 13.2 共用口算加减、判分和猜数比较。随机源、题目解析、分数和本局状态各端独立。
- 13.3 共用双表情切换、余韵强度、故事语音间隔与阶段。真实音频检测和渲染仍归各端。
- 13.4 共用故事首动作、第二动作时机。终端负责一次性消费、插话清理与保护。网页用 Canvas 示意，不能向实体下发动作。
- 13.5 手机配对后空闲时在更多选项选择本地预览。预设惊讶转微笑、故事两段动作、数字回脸。模拟说话强度，不调用 Live。轻点脸部结束。设备打开 GPT-LIVE 时输出 MoonBit probe，要求返回 13。us 是 1000 组故事阶段、剩余秒数和淡出计算的总时长，internal_delta 为两次堆快照差，受并发任务影响。

本次复用 moon13-voice，使用 firmware.sh resume moon13-voice。与同路径基线相比镜像 3757936 → 3759008 字节，静态 DRAM BSS +16 字节，IRAM 代码和 DRAM data 均不变。已验证完整链接、备份、分区、共享函数、33 项 CTest、开启 MoonBit 的 Alpha 用例、120 组卡片对照、其他接口边界断言、移动服务 5 项测试和 Chromium 模拟。移动服务已发布，首页及脚本与本机一致。iOS 新版听感待验证。

### 2026-12-23 · ESP32-S3 真机验收

应用分区写入校验通过。启动自检返回 13，校验和 51251，1000 组计算耗时 460 微秒，两次内部堆快照差为 0 字节。快照不代表整个通话无分配。

约四分钟的通话中，用户确认数字和判分自动回脸、组合表情、情绪淡出、庆祝动作、故事节奏与插话均正常。第一段故事采样顺序为好奇、惊讶、开心、思考、平静。第二段插话时表情回归平静，音频中断计数同步增加。接收队列丢包为 0，重新缓冲 11 次，最长收包间隔 481 毫秒，用户反馈声音流畅。挂断后动作和追踪均关闭。长时间运行仍待观察。
