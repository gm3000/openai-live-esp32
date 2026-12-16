# StackChan Mac Host V0.6.5

[混合版部署与验证](../examples/stackchan_hybrid/README.md) 使用原配对端口。Signal 只代办 WebRTC 会话协商，Vision 单独收发灰度分片和人脸位置。两者都不启动音频中转。v065 以完整清单校验旧版和新版工具，托管搜索只允许无附加选项的 web_search。照片经设备的 Live 连接发送，主机人脸检测服务不处理照片。切换服务前请先挂断并关闭追踪。服务每次处理一个连接，视觉连接超过 3 秒没有收到数据会释放。

## V0.5.4.3 音频中转

配合 [V0.5.4 局域网终端](../examples/stackchan_terminal/README.md) 使用。常驻服务只负责等待配对设备，发起通话才启动 Live 子进程。使用追踪需 V0.5.4 固件。下面的 V0.5.0 说明仍适用于单独测试 Mac 音频。

## V0.5.4 本地视觉

`server/build.sh` 同时构建 Objective-C++ 检测库，使用系统 Vision 框架。每个会话独立重组 V 事件，像素只交给本地检测线程，不进入 Live 子进程。G 事件返回帧标识、人数类别和单人中心点。无脸、多人、过期、错误均不提供有效目标。正常结束时日志仅记录帧数、单人命中、错误、过期和时延等统计。测试需要正常的 macOS Vision 和本地回环套接字权限，黑图测试不调用摄像头。

## V0.5.4.1 播放时钟修正

- V0.5.4 首轮真机通话约 208 秒。Mac mini 处理 355 幅图，单人 311 幅，检测错误和过期均为 0。终端重新预缓冲 15 次，其中关闭追踪后仍增加 5 次。主机补静音 470 帧，缩短停顿 653 帧，终端和主机均无队列溢出。结束时终端发送 10370 帧、接收 10166 帧。用户反馈有卡顿。
- 旧逻辑在补静音的临界点反复重置发包时间，导致多次轮询偏差累积。现保留连续的 20 ms 时钟，只有调度落后超过 240 ms 才重新定位。日志增加 clock_resets 和 max_late_ms。主机独立更新，终端仍为 V0.5.4。
- 合成回归测试每 3 秒暂停输入后再集中补齐，轮询间隔 3–7 ms，持续 120 秒。暂停 200、460、620 ms 时，旧版最后分别少下发 7、56、86 帧，新版均为 0。统计包含补静音，不代表还原丢失的语音。主机 50 项测试和 RTP 乱序检查通过。

## V0.5.4.2 保留语音停顿

- V0.5.4.1 真人复测时，用户反馈关闭追踪数到四出现卡顿，后续部分数字突然加速，开启追踪后更明显。终端发送 4106 帧、接收 4104 帧，队列丢帧和重新预缓冲均为 0。Mac mini 的 83 秒会话中有 245 帧补静音、238 帧静音裁剪，无溢出。最长收包间隔在首个视觉结果前已达 397 ms，之后上升到 694 ms。以上统计无法确定具体数字对应的音频事件或证明追踪造成了网络抖动。
- V0.5.4.2 移除常规低音量裁剪。Mac mini 首次收到完整 PCM 帧后预留 560 ms 再开始下发，控制消息和麦克风上行不等待播放。发声、字幕与动作之间可能发生时间偏差，插话后可能多听到旧回答。挂断直接舍弃待发音频。
- 53 项主机测试通过。模拟连续数字和停顿，分别延迟 231、278、397、452、694 ms 后补齐数据，1100 帧输入与输出逐帧一致。模拟只覆盖延迟到达，不保证真实丢包时的效果。

- V0.5.4.2 真人复测约 164 秒，用户反馈语音明显更流畅，插话反应变慢。终端丢帧、重新预缓冲均为 0，主机补静音 11 帧，溢出 0 帧，视觉检测处理 316 帧。USB 停止后两端均已关闭会话。

## V0.5.4.3 插话

- 当主机最近 320 ms 内下发过有声帧且新一轮用户转写开始时，跳过尚未下发的旧回答。转写增量间隔不足 1.2 秒视为同一轮。对由至少 160 ms 静音分隔的后续语音保留起音。已发往终端的音频不会撤回。该策略依赖转写到达时间和能量判定，可能有误判，不能保证消除所有拖尾。
- 短回答后连续安静至少 1.2 秒时恢复常规储备。日志 Interruption removed_ms 仅代表跳过的队列长度，不等于真人感受到的延迟。57 项主机测试和 RTP 乱序检查通过。

- V0.5.4.3 动作和追踪关闭时复测约 102 秒，用户反馈旧数字停下仍有轻微延迟。主机触发 5 次队列处理，累计移除 74 帧，不等同于 5 次真人插话。最长收包间隔 958 ms，补静音 35 帧，溢出 0 帧。终端收发 5014/5041 帧，播放队列丢弃和重新预缓冲均为 0。通过 USB 停止，主机确认 session.closed。未测量人声起点到扬声器停止的实际延迟。

## 播放节奏与验证

- Mac 的 RTP 乱序等待上限为 100 ms，最多暂存 24 包。只有序号不连续时才等待。原 ESP32 默认仍为 40 ms 和 8 包。
- Mac 按 20 ms 一帧下发 PCM。短暂断流先利用机器人已有的 240 ms 预缓冲，允许落后 7 帧。恢复时最短发送间隔为 8 ms。长断流补静音，保留原始停顿。主机积压超过 80 帧才从队首丢弃。控制消息不在播放队列中排队。
- 日志 Playout 记录主机排队峰值 peak、补静音帧数 padded、预留时间 reserve_ms、超限丢帧 overflow。终端串口另记播放队列 drops 和重新预缓冲 rebuffer。长时间断流可能造成可听停顿和插话延迟。
- 在 server 目录构建后执行 `.venv/bin/python -m pytest -q tests` 和 `cmake --build build --target stackchan_reorder_test && build/stackchan_reorder_test`。
- 在历史版本 V0.5.3 的合成测试中，第 1 秒起延迟 771 ms 再集中释放，所有源帧最终均到达。旧版模拟终端丢弃 7 帧，新版按序播完 300 帧，另插入 32 帧静音。该实验不包含真实丢包。

## V0.5.3 真机短测

2026-12-16，Mac mini V0.5.3 配合 StackChan V0.5.2。用户确认连续数到三十流畅，插话后及时改答“蓝色”，未听到旧数字续播。挂断后重新连接串口，两次读取均为空闲，发送 1968 帧、接收 1901 帧、播放队列丢弃 0 帧、重新预缓冲 5 次、队列深度 0。原串口监测窗口未覆盖通话过程，无法定位重新预缓冲的时间。后续重新连接 Mac mini 后核对到相同的 1968 帧上行，主机补静音 107 帧，缩短停顿 159 帧，溢出 0 帧。以上仅为一次短测结果。

## V0.5.0 单机测试

单会话、按需运行的 macOS 原型。每次进程创建一个 GPT-Live 1.1 会话。复用仓库的 components/live 和 packages/peer，Mac 上使用 libopus。协议为 Live WebRTC，语音通道为 Opus，控制通道为 oai-events。麦克风和终端边界为 24 kHz、单声道、16 位小端 PCM，每帧 20 ms。无机器人连接，无运动工具，无常驻网络监听。当前版本以命令行验证为主。

## 本地构建

在仓库根目录执行。开发机需要 Xcode Command Line Tools、Apple Silicon、Python 3.9 或更新版本、CMake 3.24 或更新版本、Ninja、Homebrew cjson 和 opus 静态库。原生构建优先复制已有 ESP 开发环境的依赖源到独立目录，如不可用会由上游 CMake 下载锁定版本。构建不会修改原始 ESP 依赖。

```sh
cd server
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./build.sh
.venv/bin/python -m pytest -q
```

离线测试需允许本机 UDP 绑定，不调用 API。原生库为本机构建，目标 Mac 需要相同架构且支持构建所用的 macOS 部署目标。通过 otool -L 和 otool -l 查看依赖与最低系统版本。

## 会话与音频测试

在 server 目录运行。以下命令会消耗 API 额度。从当前用户的 ~/.config/openai-live-esp32/api-key 读取单行密钥，权限 600。不要通过命令参数传递密钥。默认不保存音频、密钥或对话文本。--captions 将识别内容打印到终端，用于固定测试句。真实对话时请注意隐私。

```sh
.venv/bin/python host.py probe --captions --seconds 20
.venv/bin/python host.py tool --captions --seconds 25
.venv/bin/python host.py interrupt --captions --seconds 30
.venv/bin/python host.py count --captions --seconds 45
.venv/bin/python host.py mic --seconds 180
```

前四项使用 macOS Tingting 合成音频并在内存中解码回包，不需要麦克风，不播放声音。依次核对回答“五”、工具回传 V0.5.0、数数中途改答“蓝色”、完整数到三十。语义以字幕和听感为准，退出码只检查基本会话、语音、工具或打断条件。mic 使用默认输入输出，首次运行需要授权麦克风，建议佩戴耳机避免回声。按 Ctrl+C 结束。一次对应一个进程，不自动重连。

## Mac mini

在 MacBook 构建后，通过已核验主机身份的 SSH 部署。部署只传送两个 Python 文件与原生库，检查 SHA256，远端用系统 Python 创建专用 .venv。远端须具备 python3、macOS say、可验证 HTTPS 的系统证书和独立配置的 Key。若缺少 CA，请安装 certifi 或正确配置受信任的 CA，不关闭证书校验。

```sh
mini='你的账户@你的Mac-mini.local'
./deploy.sh "$mini"
ssh "$mini" 'cd ~/.local/share/stackchan-host/v050 && .venv/bin/python host.py probe --captions --seconds 20'
.venv/bin/python terminal.py "$mini" --seconds 180
```

terminal.py 使用 MacBook 的默认音频设备，通过 SSH 向 Mac mini 的 pipe 模式传输原始 PCM。WebRTC、API Key 和工具留在 Mac mini。此通道仅用于主机对照，SSH 的排队延迟也可能影响听感。新一代 ESP32 局域网音频协议不属于本阶段。

## 指标

- startup_ms 为进程开始建连至 session.started 的耗时。first_voice_s 从会话就绪起算，包含测试提问时间。
- rx、skipped、reordered、late 和 max_gap_ms 分别表示已接受的 RTP 包、播放前跳过的序号、乱序、过晚到达和最大接收间隔。skipped 不直接等同于公网丢包数。
- concealed 为 Opus PLC 合成帧数。每个缺口最多补 6 帧，无法还原原始音频。max_decode_jitter_ms 是按解码回调时间计算的平滑偏差峰值，包含本地调度与重排影响。
- 麦克风终端从 240 ms 起播。underflows 和 overflows 在 mic/terminal 代表播放队列耗尽或超限，在合成测试中按 20 ms 虚拟时钟估算。pipe 模式应看终端的实际播放指标。
- 对照时保持同一个节点、同一条提示和同一输入音频。Mac mini 与机器人之间的网络、时间、代理节点或路由不同都可能影响结果。

## 临时 SSH 会话与终端测试

临时复用连接时，在 MacBook 的 server 目录执行下列命令。使用已核验主机身份的目标，以实际账户名和主机名替换 mini。控制套接字只在连接存活期间有效。

```sh
export STACKCHAN_SSH_SOCKET="$HOME/.ssh/stackchan-v050.sock"
ssh -M -S "$STACKCHAN_SSH_SOCKET" -o ControlPersist=20m -fN "$mini"
.venv/bin/python pipe_check.py --host "$mini" --mode probe
.venv/bin/python terminal.py "$mini" --seconds 180
ssh -S "$STACKCHAN_SSH_SOCKET" -O exit "$mini"
unset STACKCHAN_SSH_SOCKET
```

pipe_check.py 会将 MacBook 合成的固定问题发给 Mac mini，接收解码后的语音并模拟播放，无需麦克风。terminal.py 才会打开本机麦克风与扬声器。日常已配置 SSH 密钥登录时可省略套接字相关命令。部署文件在连接关闭后保留，测试结束时不保留活动的 API 会话。
