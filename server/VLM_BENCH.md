# V0.15.0 本地视觉模型基准

本阶段仅在 Mac mini 上跑独立测试，未更改 StackChan 常驻服务、设备固件、代理和原 Ollama 应用。测试程序仅连接本机回环。样本来自 [COCO 2017 验证集](https://cocodataset.org/#download)，不使用家庭摄像头、语音、API Key 或历史对话。模型和公开图片留在测试目录，Git 中只放脚本与统计。

## 输入与计时

- 杯子、手机、瓶子、高脚杯、香蕉、遥控器各 4 张。按分割面积排序，排除 crowd、短边小于 36 像素的标注和类内重复图像。依据标注框裁出带周围环境的区域，转灰度、等比补边至 320×240，编码为 JPEG，质量 70。各模型读取同一份哈希校验的样本。
- 本轮有 24 个不同的原始图像 ID。标注框提供了物品位置，偏向清晰、居中的大目标。真实相机存在曝光、距离、背景和运动模糊等差异，本结果不能估算实际家庭识别率。
- 首次加载使用额外的镜像样本，单独记录加载到收到答案的时间。操作系统文件缓存不清空。其余 24 次每次只输入一张图，使用同一中文提示，不给类别选项，temperature 为 0，上限 24 个输出 token。统计完整回复的墙钟时间。P95 采用排序中的第 23 项。冷启动不计入中位数或 P95。
- 只评价主体命名。自动计分按脚本中的中文名称及近义词匹配，另核对输出与类别。小样本下每一张约占 4.2 个百分点。
- RSS 采样为 runner 的进程驻留量，不能直接代表 Metal 占用或全机内存增量。Qwen 对照脚本在启动前、首次回答后和结束时记录进程驻留量、系统压力及交换量。避免与 Ollama 报告的 GPU 加载量相加。
- 图像推理计时不含机器人采集、传输、Live 委派和语音合成。没有作并发通话或开放场景的验收。

## 复测

本机测试根目录为 `~/.local/share/stackchan-host/v0150`。独立运行时取自 [Ollama v0.40.23](https://github.com/ollama/ollama/releases/tag/v0.40.23) 的 darwin.tgz，SHA256 为 `db9a87f4340ab65a2231d728f15a44cb63532c6882994dc3bdb16469e53093ed`。下载的每层文件按官方注册表的长度及 SHA256 校验。运行环境为独立 Python 虚拟环境和 Pillow 13.0.0，脚本为本仓库 server/vlm_bench.py。

在该目录下启动临时服务，测试结束后在这个终端按 Ctrl+C 关闭。

```sh
export OLLAMA_HOST=127.0.0.1:11439 OLLAMA_MODELS="$PWD/models"
export OLLAMA_NO_CLOUD=1 OLLAMA_MAX_LOADED_MODELS=1 OLLAMA_NUM_PARALLEL=1 OLLAMA_CONTEXT_LENGTH=2048
runtime/ollama serve
```

在另一个终端进入同一目录，使用已校验的本地权重和 samples/cases.json。重建样本可将 COCO 的 instances_val2017.json 放在当前目录，命名为 val.json，再运行 `.venv/bin/python vlm_bench.py prepare`。复测会更新本机同名结果文件。

```sh
for size in 2b-instruct 4b-instruct; do
  for tokens in 96 0; do
    .venv/bin/python vlm_bench.py "$size" --tokens "$tokens"
    sleep 2
  done
done
```

`--tokens 0` 使用 [Ollama Generate API](https://docs.ollama.com/api/generate) 的默认图像处理。`--tokens 96` 使用同包的 [llama-server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) 和同一组 GGUF 文件，绑定 127.0.0.1 的 11440 端口，将图像 token 范围设为 32 到 96，关闭提示缓存。两种运行方式还存在聊天模板、缓存和服务接口差异，速度差异不能完全归因于 token 数。

使用 [Qwen3-VL 的完整 Instruct 标签](https://ollama.com/library/qwen3-vl/tags)。本次查询的简写 2b 和 4b 指向 Thinking 权重。初测 2b 简写时，24 个输出 token 全部耗尽且最终答案为空。该轮不参与正式比较。

## Apple FastVLM 离线复测

使用 [Apple 的 Core ML 和 MLX 版本](https://github.com/apple/ml-fastvlm/blob/main/app/README.md)。测试使用 Python 实现推理路径，未对 Swift App 做性能测量。图像按官方处理器设置双三次插值至短边 1024 并居中裁切，像素缩放至 0 到 1，Core ML 输出 256 个视觉 token。按官方 Swift 模板将这些向量放在用户文本之后，使用 MLX 做贪心解码。每次使用新的 KV 缓存。比较各模型时以相同的输入 JPEG 为准，模型内部的可见范围和视觉 token 数量会有差别。

将 fastvlm_bench.py 和 vlm_bench.py 放到同一测试目录，使用 Python 3.13。下列命令会下载约 9 GB 的公开权重。已有本次权重、元数据及独立环境时可直接运行末尾循环。

```sh
python3 -m venv fast/venv
fast/venv/bin/python -m pip install mlx==0.32.5 coremltools==9.0 numpy==2.5.5 Pillow==13.0.0 tokenizers==0.22.2
fast/venv/bin/python - <<'PY'
import json
import pathlib
import urllib.request
from huggingface_hub import snapshot_download

for name, revision in {
    '0.5B-fp16': 'd241b8ae8acc23e319d79b1022fcba6a967046a3',
    '1.5B-int8': '924716f32f1dbb29e8d2b62aac9010039ebc1ad7',
    '7B-int4': '1aeadbaaba011276f3dcda9582e5e64e2a90873a',
}.items():
    repo = 'apple/FastVLM-' + name
    url = f'https://huggingface.co/api/models/{repo}/revision/{revision}?blobs=true'
    with urllib.request.urlopen(url) as response:
        meta = json.load(response)
    assert meta['sha'] == revision
    pathlib.Path(f'fast/{name}.json').write_text(json.dumps(meta))
    snapshot_download(repo, revision=revision, local_dir='fast/'+name,
                      allow_patterns=['*.json', '*.safetensors', '*.mlmodel', '*.bin'])
PY
for model in 0.5B-fp16 1.5B-int8 7B-int4; do
    fast/venv/bin/python fastvlm_bench.py "$model"
    fast/venv/bin/python fastvlm_bench.py "$model" --english
done
```

脚本复核大文件的 SHA256。计时从解码 JPEG 到得到完整答案，另记图像预处理加编码、首个 token 和进程峰值 RSS。首次加载不含校验和 Python 导入。系统的 Core ML 编译缓存可能已预热。MLX 分配峰值与进程 RSS 有重叠，不可相加，也不含全部系统代管的加速器资源。


## 统一复核

把 vlm_review.py 和 fastvlm_controls.py 一起复制到测试目录。使用下面的命令复核同一批样本，并单独检测无物体场景。

```sh
fast/venv/bin/python vlm_review.py results-?b-instruct-96.json results-fast-*.json
for model in 0.5B-fp16 1.5B-int8 7B-int4; do
    fast/venv/bin/python fastvlm_controls.py "$model"
done
```

首轮遥控器误用了类别 65，旧数据已排除。本轮遥控器为类别 75。复核脚本核对各份结果中按顺序排列的类别、图像 ID 和 JPEG SHA256，组合指纹为 `fc65eb0db2b41058933886278f6f5b13c3a5961a5f72def2295d103e850a91f4`。

各运行器保存的 hit 仅作初筛。汇总使用 vlm_review.py 的双语类别匹配，接受 iPhone、Wii Remote 等名称，剔除顿号列举及跨类别命中，普通玻璃杯不算高脚杯。只评价物品大类，不能衡量品牌、细节真实性或是否严格按要求只报一个名词。词表在查看部分输出后完善，属于探索性复核。英文短提示未列出类别，也没有中文提示中的不确定性要求，两轮同时改变了语言和指令内容。负控另加一轮英文提示，明确要求没有清楚物体时回答 unknown。

## Mac mini M2 16 GB 实测

2026-12-17，macOS 15.1.1。每项为 24 张，耗时单位为毫秒。前三类分别为杯子、手机、瓶子，分母各为 4。Qwen 取 Instruct 版，图像 token 上限为 96。

|模型|提示|原始命中|统一复核 /24|杯 / 手机 / 瓶|中位|P95|首次含加载|MLX 峰值 MiB|
|---|---|---:|---:|---|---:|---:|---:|---:|
|Qwen3-VL 2b-instruct|中文|14|14|2 / 4 / 1|367|391|1756|—|
|Qwen3-VL 4b-instruct|中文|15|15|2 / 3 / 1|716.5|780|3534|—|
|FastVLM 0.5B-fp16|英文|4|16|2 / 3 / 2|576.5|662|2430|1424|
|FastVLM 0.5B-fp16|中文|10|10|1 / 3 / 0|549.5|766|3626|1435|
|FastVLM 1.5B-int8|英文|12|12|0 / 3 / 1|694|714|2456|2221|
|FastVLM 1.5B-int8|中文|11|12|1 / 3 / 0|696|996|2950|2245|
|FastVLM 7B-int4|英文|12|13|1 / 2 / 1|2024|2082|4438|4451|
|FastVLM 7B-int4|中文|11|11|1 / 1 / 1|2021|2071|4646|4467|

原始分数使用各脚本的内置规则。英文初筛只接收词表里的短答，因此 0.5B 英文只有 4 次命中。按大类复核后有 16 次包含正确的物品名，部分回答还编造了品牌等细节。不可直接转述英文原文。0.5B 的 16 次中，杯子、手机、瓶子合计 7/12，和中文 Qwen 2B 持平。英文提示只对 Apple 模型测试。

负控为黑、灰、白、灰度渐变和伪随机噪声各一张。中文提示下，1.5B 将灰色和渐变图说成疑似金属物体，7B 将纯灰图说成相机。英文加 unknown 要求时，7B 在前四张拒答，但把噪声说成电视屏幕。0.5B 会描述灰色方块、背景和纹理。负控不并入 24 张成绩。

优先让 Qwen 2B 和英文 FastVLM 0.5B 在同一批真实镜头画面上做成对验证。除正确大类外还应分别统计物品移走时的误报、换物后的旧答案、用户提问到出声的延迟及插话体验。当前不切换线上模型。

## 2026-12-17 真机追踪画面对比

Mac mini 本机串行处理同一份追踪 JPEG，交替运行顺序。Qwen 2B 中文与 FastVLM 0.5B 英文在 7 对样本中推理中位数分别为 356 和 622 毫秒，未计入等待新帧时间。持续数数期间语音恢复频繁，首帧较晚，无法可靠对应定时换物顺序。前 5 对仅用于延迟统计。

用户确认最后一轮为鼠标。两帧 Qwen 分别归入不确定、其他，耗时 370、380 毫秒。Apple 两帧均命中手部关键词，耗时 595、663 毫秒。原类别表遗漏鼠标，未保留图像和自由文本，不能回算正确率。后续真机页面直接展示原始输出，不设类别，也不自动打分。测试后 USB 挂断，追踪、动作关闭，原 LaunchAgent 恢复，未改固件。

## V0.16.0 常驻视觉控制台

直接访问 [视觉控制台](http://192.168.0.120:47821/)，或双击本目录的 `视觉对比.command`。页面由 Mac mini 的原 LaunchAgent 提供，MacBook 不需要运行 Python 或 SSH。控制台限来源 192.168.0.0/24，HTTP 明文、免登录，V0.16.2 起可编辑模型提示词。同一网段的其他设备在追踪开启时也能看到画面和模型回答，含通话期间的追踪。关闭浏览器不会关闭机器人上的摄像头，请在设备上关闭追踪。

在设备空闲时上滑，长按右下角“追踪关”。独立连接使用现有配对端口 45151 的 LocalVision 消息，单独校验并隔离之前的 Live 上下文。不启用语音、Sideband、云端看物或舵机。轻点眼睛图标或右下角按钮关闭。开始 Live 时关闭空闲追踪，通话中可再按原方式开启追踪和 VIEW。动作限制与 VIEW 授权策略不变。音频恢复期间 Live 追踪仍优先保证语音。

控制台读取最近的灰度 JPEG。模型只在有浏览器观察和新画面时加载，Qwen3-VL 2B 中文与 FastVLM 0.5B 英文依次处理同帧，显示原话，不预设类别。仅在内存中保留最新帧、比较中的输入与上一组结果。关闭追踪时清除预览，过期结果按会话丢弃。最后一次推理后空闲约 30 秒释放推理进程。模型未运行时 Apple Vision 仍可为已开启的追踪提供眼神坐标。

此处记录 v0161 到 v0162 的历史升级。当前部署步骤见 [LIVE_HINTS.md](LIVE_HINTS.md)。升级前先让机器人空闲。服务端保留 v0141 的虚拟环境和检测模型、v0150 的运行时和权重。回退常驻服务可在 Mac mini 执行以下命令，回退至 v0161 后需要刷新页面。

```sh
cd ~/.local/share/stackchan-host/v0162
.venv/bin/python activate_console.py --rollback
```

验证已覆盖加密的 LocalVision 回环、公开 JPEG 的同帧推理、关闭清屏、空闲模型退出、MacBook 局域网访问与设备心跳。

### 2026-12-17 独立视觉真机验证

只写 0x10000 应用，烧录哈希验证通过，固件 SHA256 为 `a33422595d7e01c5266528ad25c13860ca26e08bf09b018f9ab335965a8cfa40`。启动提示仍写 V0.14.0，已在源码更正，设备未为此再烧录。首次空闲追踪约 82 秒，设备完成 351 帧，8 次检测超时，约 4.3 帧/秒。busy、peer、tx、rx 和 actions 均为零。五组成对抽样耗时中位数为 Qwen 353 ms、Apple 553 ms。用户确认两款模型回答和画面都更新，偶尔卡顿，关追踪后清屏。另观察到一次网页请求超时，未定位卡顿的唯一原因。未对物品识别准确率打分。


## V0.16.1 视觉流畅性

- 网页通过同源 /events 长连接接收帧号与对应图像，只有图片变化时才传图。慢客户端跳过旧帧。刷新一次原页面以切换到新版。旧 /data 接口仍可用于诊断。
- 左侧 Qwen 最新回答标记其输入帧号，可能落后于左侧预览。右侧仅显示两款模型均完成的同帧结果。页面 FPS 为 Mac mini 最近最多 32 帧的接收速率，不等于模型调用频率。
- 仅独立模式使用 110、167、240 毫秒分级采样。弱信号保留 500 毫秒限速，通话保留原语音优先策略。跳过采样时不额外丢弃下一张传感器画面。已成功传过帧的独立连接断开后加快重连，连续握手失败保留退避。
- M2 上对相同 12 张公开 JPEG 比较，两模型串行总中位 878.5 毫秒，并行 861 毫秒，12 组结果一致。采用 Qwen 先返回、FastVLM 后补齐的串行方案。公开样本连续换帧验证 8 组，首次回答比完整对比中位提前约 526 毫秒，未发现帧号错配。

### 2026-12-17 V0.16.1 独立视觉真机对照

设备应用 SHA256 为 `294dea6821edbc5211f25f5fa7841614fb8c7860253c74d22f319da62eaf26bf`。原厂备份校验与分区表比对通过，仅写 0x10000 应用，esptool 回读哈希校验通过，串口确认 V0.16.1。开机默认无追踪、无动作、无 Live。

以开启追踪后的设备心跳为界，前 82.626 秒完成 394 帧，4.77 FPS，记录 17 次检测失败或超时。上一版约 82 秒完成 351 帧，8 次超时。按完成帧与失败计数之和为分母，约从 2.2% 升至 4.1%。本轮 RSSI 中位 −29 dBm，编码与往返耗时采样中位数分别为 36 和 32 毫秒，语音收发、动作、回退次数均为零。此次未完全控制场景和无线竞争，无法单独归因。

MacBook 首次订阅在短暂重连时结束，随后另采样约 70 秒。推送端共收到 359 张预览，约 5.11 FPS，间隔中位数 153 毫秒、P95 为 253 毫秒，最长 1480 毫秒，10 次超过 500 毫秒。68 个 Qwen 先行回答、62 组完整结果。完整组推理中位数为 Qwen 365 毫秒、Apple 588.5 毫秒。推送计时不含浏览器绘制。Mac mini 已完成检测的会话日志中无检测错误与过期记录，不能排除其他环节抖动。

后续连续 81.3 秒完成 467 帧，5.74 FPS、5 次超时。按首个追踪心跳至关闭心跳计约 182 秒，设备累计完成 971 帧、22 次失败或超时，约 5.34 FPS。Wi-Fi 断线计数保持为 0。两段差异较大，不能仅凭平均帧率认定卡顿已消除。最后通过 USB 结束独立视觉，心跳确认追踪、动作、Live 均关，内存恢复，控制台清空。


## V0.16.2 实时视觉提示词

刷新常驻控制台，展开“模型提示词”。两个编辑框分别应用或恢复默认。每项最多 400 字，允许多行。设置保存在 Mac mini 用户目录的 `~/.config/openai-live-esp32/visual-prompts.json`，同一家庭网段的控制台访问者都能读取和修改。仅修改本地视觉提示词，不会驱动舵机、启动摄像头、改变 Live 指令或修改公开基准。

实时推理最大输出 48 个 token，超长回答可能截断。修改后先清空旧回答，在下一组新帧生效，旧版本的迟到结果会被丢弃。原始基准仍使用原有提示词和 24 个 token 上限。

2026-12-17 在 Mac mini 同一个工作进程中对公开样本依次使用开放式、短答、恢复默认。两个模型都改变了输出，恢复后的文本分别与初始一致。开放式下 Qwen 约 808 ms，Apple 约 1048 ms，短答分别为 337 ms 和 573 ms。仅为单张功能检查，不能据此推断准确率。MacBook 已验证页面一致、两个模型分别保存与重置、空内容和跨站提交被拒绝。设备固件仍为 V0.16.1。
