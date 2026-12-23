# Alpha 13 · 小苹果家庭移动端

家庭站点为 https://192.168.0.120:47822/ 。Mac mini 独立用户 LaunchAgent 为 local.stackchan.mobile。保留机器人网关和 47821 控制台。每个浏览器的音轨与 oai-events 数据通道直连 Live，Mac mini 只参与鉴权、报价交换、个人资料注入和家庭工具请求。此版本没有移动摄像头、实体设备控制或跨终端通话转接。打开页面不会开始录音。默认切换应用时挂断。更多选项中选择继续通话后，仅对已接通会话保留媒体与连接。切到后台或锁屏时仍可能收音并计费。返回时尝试恢复播放，不重新申请麦克风或自动重拨。系统中断、页面卸载或手动挂断仍会结束通话。解除配对时清除偏好。倒计时是本地页面状态，挂断可继续，不提供系统闹钟，关闭页面会丢失。

## 首次使用

1. 在可信 MacBook 上，用隔空投送把 ~/Downloads/StackChan-Home.cer 发给 iPhone 或 iPad。只接受这台电脑发出的文件。用 MacBook 上的 openssl x509 -inform DER -in ~/Downloads/StackChan-Home.cer -noout -fingerprint -sha256 查看指纹。
2. 安装描述文件，系统设置的通用、关于本机、证书信任设置中完全信任 StackChan Home 47822。不要绕过浏览器证书警告。网络要求 192.168.0.0/24 可达，未启用 Wi-Fi 客户端隔离。
3. 进入 Safari 站点。配对码在 Mac mini 当前用户的 ~/.local/share/stackchan-mobile/pair.txt。用 SSH 查看，不要发到聊天或写进 Git。家庭共用配对码可用于多台设备，首次配对后颁发有效期 90 天的安全 Cookie，服务端只记录令牌摘要。配对设备可以消耗 API 额度、使用已启用的共享数据。配对码泄露时在 Mac mini 关闭服务，更换配对码并撤销 devices.json 中的令牌，再启动。手机端右上角可单独解除当前配对。主屏幕 Web App 和 Safari 的存储可能独立，按提示再次配对。
4. 点开始对话，允许麦克风。测试语音、插话、笑眼、字幕，口算题与挂断。页面不记录音视频或转写文件。家庭资料会进入当前 OpenAI 会话，明确要求保存的家庭记录等使用现有数据库。

## 本地开发与更新

在 server/mobile 下安装 package.json 依赖并运行 npm run build。开发依赖亦可用已安装的 TypeScript 5.9.2 和 Vite 6.3.6。模拟测试用 PLAYWRIGHT 指向 Playwright 模块，CHROME 指向 Chrome 程序，执行 node smoke.mjs。服务端在 server 下运行 .venv/bin/python -m pytest tests/test_mobile_server.py -q。

仓库根目录运行 STACKCHAN_SSH_TARGET=用户@主机 bash server/deploy_mobile.sh。脚本使用已有 SSH 公钥和 v100a1200 的 Python 环境，仅重启独立移动服务。需 OpenSSL 3。首次在 Mac mini 生成站点私钥，MacBook 在内存中签署 CSR 后释放签发密钥。签发密钥不落盘，不能用于续签。站点证书本次到期 2027-12-22 UTC，到期前需重新签发并在设备移除旧根、安装新根。不要把密钥、令牌、证书或配对码提交版本库。

2026-12-22 合成静音 Chrome 验证 WebRTC connected、session.started、下行 216 包、上行 237 包。模拟 pagehide 关闭音轨和连接。453 项服务端测试通过，移动浏览器模拟检查配对、口算与重复事件、进度、故事及挂断。实际 iOS Safari 还需真机验证。

## 可选 TURN 中继

刷新移动网页，打开右上角菜单，在挂断状态选择“浏览器直连”或“Mac mini 中继”。每台浏览器在 localStorage 单独保存偏好，默认直连。中继模式限制 ICE 仅收集中继候选，收集失败不提交 Live 会话，不自动改用直连。通话后重新打开菜单查看浏览器报告的实际路径。浏览器未提供选中候选时只标记路径未知。

Mac mini 独立 LaunchAgent local.stackchan.mobile.turn 由 Pion TURN 提供 UDP 3478 和 UDP 49160–49179。只在 192.168.0.120 绑定，限来源 192.168.0.0/24。不给路由器配置端口映射。网页经原 HTTPS 入口使用授权 Cookie 申请一次性凭证。来源 IP 绑定，90 秒内协商，服务端用本次 OpenAI 答复中的外网 UDP 地址和端口限制转发。会话有效期最多一小时，挂断时申请撤销。中继不解码音频。浏览器和 Mac mini 保持可达，Mac mini 仍需可用的外部 UDP 路径。

在仓库根目录设置 STACKCHAN_SSH_TARGET 后，用 Go 1.26 在 Mac 上执行 bash server/mobile_turn/deploy.sh。先安装 TURN，再构建并部署移动页面。仅更新前端不需要更新 TURN。首次启用以及更换编译版本后，注意在 Mac mini 上确认 stackchan-turn 本地网络权限。由 macOS 管理此权限，不修改系统隐私数据库。通过私有 turn.sock 的 stats 指令查看当前进程聚合计数，不记录原始音频、凭证、IP 或 SDP。

回归测试包括 server/mobile_turn 下的 go test ./... （实际 UDP 回环）、服务端 tests/test_mobile_relay.py 和 tests/test_mobile_server.py，以及 mobile/smoke.mjs 的无中继候选、模式持久化和直连回归。家庭 Wi-Fi 验收时检查只收集到 relay 候选、双向 RTP 和服务端 peer_rx、peer_tx 同步增长。NAT 映射可能使选中的本地候选显示为 prflx，网页结合仅中继策略和本地 SDP 判断路径。仅看到“中继”偏好或 HTTPS 200 不代表中继成功。

### 2026-12-22 家庭网静音验证

MacBook Chrome 使用合成静音轨，两种模式均收到 session.started，挂断后媒体轨结束、连接关闭。直连接通 2.95 秒，RTT 209 ms，下行收到 267 包、丢 30 包。中继接通 3.64 秒，RTT 217 ms，下行收到 299 包、丢 42 包。中继服务上游收发分别增加 392 和 386 包，没有新增发送错误。短测仅验证链路，不能代表真人语音体验。iPhone 与 iPad Safari 尚待实测。

### 正计时秒表

配对后轻点右上角秒表开始，轻点停止计时冻结成绩，5 秒后回脸。Live 通过 stage 的 watch_start、watch_stop、watch_status 操作同一个本页秒表。重复开始保留进度，停止后再次开始从零计时。挂断保留，刷新或关闭页面后清空。计时与倒计时互斥，手机与机器人各自独立。
