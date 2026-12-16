# StackChan V0.5.4 局域网语音与视觉终端

新项目 build 目录和配对密钥位于 ~/.local/share/stackchan-v01/terminal/。原独立版仍在 examples/stackchan 和原构建目录。保留现有 Wi-Fi、静态地址、Mesh 选择、脸部、嘴型、电量和上下滑控制。V0.5.2 增加中文字幕、模型表情、灯光和小幅动作。V0.5.4 恢复通话中的眼神和头部追踪，默认关闭。请勿将固件、配对密钥或私有配置提交 Git。

## V0.5.4 追踪

- 通话接通后上滑长按“追踪关”，或说“请打开追踪，只用眼睛跟着我”。模型调用 set_tracking，语音开启会同时关掉动作。眼睛橙色表示寻找，绿色表示锁定。轻点追踪按钮、语音关闭、挂断或断线均会停止追踪。横滑进入完整字幕时也会关闭追踪。
- 确认设备直立、头部周围留空后，可在追踪开启时长按“动作关”允许头部跟随。轻点“动作开”可恢复为只动眼睛。若有异响或受阻，立即关闭动作并断电。
- 摄像头输出 320×240 RGB565，终端降采样为 160×120 灰度。每帧 21 个认证加密分片，每次麦克风上行后最多发 5 片。每次只允许一帧在途，未完成、过期和旧开关周期的结果无效。连续四次检测超时或失败时关闭追踪。人脸检测运行在 Mac mini，图片不会写入日志或发送到 OpenAI。
- 设备沿用原有跟随滤波和动作限制。单人且位置连续才锁定，至少三次有效观察才允许步进，间隔至少两秒。Mac mini 不下发舵机角度。
- 本次编译只写应用分区 0x10000，2213392 字节，SHA256 为 `d824613de33706c26b6fbbaa017edce86d53ba11e7d6ec749190414831e4510e`。备份、分区表和写入校验通过，固件未检出本机 API Key。旧版回退文件位于私有目录 `~/.local/share/stackchan-v01/terminal/stackchan-v052.bin`。

## 构建和部署

当前配套主机为 [V0.5.4](../../server/README.md)。仅升级主机时跳过固件构建和烧录。跨版本切换前先部署新目录，在空闲时从旧版目录执行 `.venv/bin/python agent.py uninstall`，再从新目录安装。回退时反向操作。

沿用原 ESP-IDF 5.5.6 环境和 [Mac 主机环境](../../server/README.md)。在仓库根目录运行。构建读取私有 wifi.json 并生成配对密钥，未读取云端 API Key。服务使用 Mac mini 原有的私有 API Key。若已配置 SSH 公钥，可省略 STACKCHAN_SSH_SOCKET。

```sh
tools/stackchan_terminal.sh build
server/build.sh
export STACKCHAN_SSH_SOCKET="$HOME/.ssh/stackchan-v054.sock"
mini='你的账户@你的Mac-mini.local'
server/deploy_lan.sh "$mini"
ssh -S "$STACKCHAN_SSH_SOCKET" "$mini" 'cd ~/.local/share/stackchan-host/v054 && .venv/bin/python agent.py install'
```

在 Mac mini 用户登录后，LaunchAgent `local.stackchan.voice` 自动启动并监听 192.168.0.120:45151。仅允许来源为 192.168.0.231 且能通过新版配对握手的终端。Mac mini 需保持唤醒。仅在通话时启动云端会话子进程。停止通话后监听服务继续运行。私有目录内的 listener.log 记录运行指标，不保存音频和字幕。安装命令会重启已有服务，请在空闲时使用。

在 Mac mini 上进入 `~/.local/share/stackchan-host/v054` 执行 `.venv/bin/python agent.py status` 查看加载状态，用 `lsof -nP -iTCP:45151 -sTCP:LISTEN` 核实监听。执行 `.venv/bin/python agent.py uninstall` 停止并移除登录项，保留私有配置。未安装常驻服务时可在 MacBook 使用 `server/test_terminal.sh "$mini"` 临时测试一次，最长 15 分钟。

机器人上滑点开始，收到 Live 就绪后才开启音频。轻点左上角通话图标或上滑点停止。断线回到本地，需手动再开始。会话会消耗 API 额度。

仅在核对设备、原厂备份、上版分区表和用户确认后运行以下命令。请保持 USB 连接底座。烧录脚本固定仅写 0x10000 应用分区。原独立固件保存在 ~/.local/share/stackchan-v01/build/live_stackchan.bin，回退也需单独确认。

```sh
PORT=/dev/cu.usbmodem22201 tools/stackchan_terminal.sh flash
PORT=/dev/cu.usbmodem22201 tools/stackchan_terminal.sh monitor
```

## 协议与本轮验证

Mac mini 和机器人间采用终端主动连接的 TCP，禁用 Nagle。先通过 HMAC-SHA256 验证双方随机数，再派生两个方向独立的 AES-256-GCM 密钥，认证消息类型与单调序号。双方使用同一份 protocol/lan.cpp。应用层语音每帧 20 ms，24 kHz 单声道 PCM16，960 字节；初始播放预缓冲 12 帧。该协议用于已配对的家庭局域网原型，不开放到公网。

- UDP 初测回环成功，跨机回复遇到 errno 65。改用加密 TCP 后完成测试，后续未重新对比授权后的 UDP。
- 19 项主机测试通过。MacBook 模拟终端，算术测试 2.475 秒就绪，收发各 498 帧。插话测试 2.882 秒就绪，收发各 804 帧，插话后检测到 35 帧有声数据。数到三十测试 3.525 秒就绪，发出 1554 帧、收到 1553 帧。三次各有一次模拟缓冲耗尽，子进程均正常关闭。未保存对话音频。
- 已确认独立版与终端版分区表一致，原厂备份和 V0.4.0 应用哈希核验通过。终端应用 2129008 字节，SHA256 为 `c4aed0cde1dccf008add7fb24065bf26a6a97dd2939e6b07878ceae639952002`，未检出本机 API Key。真机烧录校验通过。

## V0.5.2 验证

- 新增 JoinV2 和独立加密事件帧。主机通过本地数据报传递字幕、表情和回执，音频保留原来的 PCM 管道。模型只可请求 set_expression。设备本地检查参数和动作开关，在独立任务复用原有舵机控制与保护。每次通话动作默认关闭，长按开启、轻点关闭。
- 28 项主机测试通过。备份哈希及分区表比对通过，固件中未发现本机 API Key。应用 SHA256 为 `893e0369a100c95f912842212c9b940964290c35e8dc21fa66d2f1de90225eff`。已核实 Mac mini 用户登录服务加载和监听。应用分区写入 2173440 字节，烧录哈希校验通过。设备检测到 12 颗灯和两个舵机，启动时扭矩关闭。
- 首轮触屏启动，Mac mini 在 2634 ms 后就绪。约 42 秒内未记录触屏停止事件，USB 停止后 17 ms 记录 audio closed，收发帧数固定为 2103 和 2101，队列归零。主机记录 session.closed、child=0。此轮终端丢弃 13 帧，重新预缓冲 2 次，尚未确认触屏挂断或听感。
- 第二轮用户确认中文字幕实时更新、笑眼橙灯和挂断图标正常。设备收到两次 Happy（80%，4000 ms，无动作），主机记录两次工具回执。按下左上角后同一毫秒记录 agent_press 和 stop source=touch，23 ms 后 audio closed，收发计数固定在 1675 和 1687，播放队列清空、丢弃 0 帧、重新预缓冲 1 次。主机记录 session.closed 和 child=0，常驻监听仍在。
- 第三轮用户确认笑眼、橙灯、点头回位和语音正常。动作开关由开回到关，模型请求 Happy 和点头，执行 957 ms，反馈 ok=1、cancelled=0。触屏挂断后 16 ms 关闭音频，收发计数固定为 2001 和 2005，主机 session.closed、child=0。终端丢弃 53 帧，重新预缓冲 4 次，其中至少 42 帧在动作请求前就已丢弃。主机最长收包间隔 771 ms。短测听感正常，仍需评估网络抖动下的长通话。
- 挂断验收需同时观察 agent_press、stop source=touch、audio closed、收发计数停止增长和主机 session.closed。先测动作关时的字幕、表情灯光和连续对话，再确认底座供电、机器人直立、头部无阻挡后单独开动作测试。若受阻或异响立即关动作并断电。

## V0.5.1 首轮真机测试

- 确认设备身份和固件哈希后仅写应用分区，写入校验通过。7332 ms 获得 IP，21679 ms 完成局域网配对，24754 ms 收到 Live 就绪。启动时 I2S 有两条尚未启用通道的 disable 提示，随后正常收发。
- 用户确认回答正常，数到三十流畅，插话后及时停下并改答蓝色。通话使用 Mac mini 的临时前台服务，不记录语音和字幕。
- 用户反馈看到了就绪，串口此时却仍显示 active=1 且收发计数持续增加。USB 停止后 152388 ms 控制器报告 Live=0，154402 ms 空闲并已清空播放队列。Mac mini 收到 session.closed，子进程正常退出。首轮无法确认触屏停止成功。
- 全程约 128 秒，终端发送 6382 帧，收到 6383 帧，播放队列丢弃 5 帧，重新预缓冲 4 次。5 帧丢弃出现在最后一个采样区间。Mac mini 接收 6444 个 RTP 包，跳过 19 个序号，最长收包间隔 641 ms。无永久监听服务。

## V0.5.1 触屏挂断复测

- 从触屏启动，用户观察到轻点麦克风后两秒内出现灰色对勾。串口在 216053 ms 报告 Live 就绪，236871 ms 报告 Live=0。期间接通满 20 秒的 USB 自动停止命令也已发出，无法独立确认挂断由触摸触发。
- 237577 ms 确认 busy=0、active=0、queue=0，发送 1041 帧、接收 1042 帧，之后计数保持不变。Mac mini 会话结束，子进程正常退出，确认 45151 端口已停止监听。
- 后续复测应分别记录触摸命中、停止请求来源与音频停止时间，确认触屏挂断后收发计数停止增长。
