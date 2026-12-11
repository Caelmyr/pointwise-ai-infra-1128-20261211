# BayTape 数据契约

标识由 ASCII 字母、数字、点、下划线和短横线组成，首位为字母或数字，最长 64。每个动作带 `tape`。站点时间坐标为有符号整数秒。所有 `window` 和 `restricted` 按 `[start, stop)` 计。`earliest` 和 `latest` 都是同一标记的可含端点站点时间。录音机整秒与源帧坐标之间按 `rate` 换算。两台钟在一条录音内的步长相同。

| 动作 | 额外输入 | 返回结果 |
|---|---|---|
| `register` | `rate`、`markers`、`restricted` | 录音编号和初始采集修订 |
| `append` | `strip` 物件含 `start`、`samples` | 片段计数、当前采集修订和是否改变内容 |
| `diagnose` | 无 | 当前偏移、证据状态、观测数、各标记区间、相邻标记间隔 |
| `catalog` | 无 | 源时间覆盖、站点时间覆盖、对时结论、草稿及已签发编号 |
| `schedule` | `window` | 对给定范围内可交接及受限范围的排班视图与对时结论 |
| `levels` | `window` | 本机查看逐秒输入峰谷和原始帧范围（需唯一钟面） |
| `draft` | `ticket`、`window`、可选 `refresh` | 草稿描述和 WAV |
| `preview` | `ticket` | 原草稿 |
| `issue` | `ticket` | 已签发件 |
| `get` | `ticket` | 已签发件的 WAV 与摘要 |
| `receipts` | 无 | 该卷已签件的请求范围、修订和摘要索引 |
| `waveform` | `ticket`、`frame_start`、`frame_stop`、`bucket_frames` | 已签件的选定帧范围波形桶 |
| `play` | `ticket`、`target` | 消费端接受的已签发件 |

`markers` 中每条含名称 `name`、录音机秒 `tick`、站点秒 `earliest` 和 `latest`。`strip.start` 是录音机帧号，`samples` 是 signed-16 位 PCM。单声道片段按整数秒对齐；重发同内容不增加修订，覆盖冲突拒绝。零幅值可以是真实录音。

对时按闭区间交集求解：每条标记给出可行钟差 `[earliest-tick, latest-tick]`（端点包含），一卷的可用钟差是全部区间的交集。`diagnose` 在既有 `offset`、`observations`、`outside`、`station_spacing`、`margins`、`translated`、`extent` 之外返回 `status` 与 `resolution`：`unobserved`（无标记，`offset=null`）、`unique`（交集为单个整数，`offset` 等于该值，`resolution.feasible_offset=[o,o]`）、`ambiguous`（交集含多个整数，`offset=null`，`feasible_offset=[lo,hi]` 且 `candidate_count=hi-lo+1`）、`conflict`（交集为空，`bounds=[max lower, min upper]` 可能倒置，`outside` 列出全部标记）。只有 `unique` 允许生成摘录；其余状态下 `draft`/`issue` 返回校验错误（HTTP 422、CLI 退出 2）。

`positions` 给出 WAV 的逐秒坐标（恒为请求窗口的全部整数秒），`holes` 标识这些坐标中未取得源声音的位置。`available` 和 `hole_spans` 给出对应闭开区间。资产另含：`restricted_seconds`/`restricted_spans`（落在 `restricted` 站点坐标内的秒与裁剪区间）、`timeline`（逐秒 `status` 为 `audio`/`silence`/`missing`/`restricted`，以及 `captured`、`allowed`、`zero_amplitude`、`wav_frames`、`source_frames`）、`deliverable_ranges`（已收录且未受限的可交接区间）、`station_frame_ranges`（站点区间与 WAV 帧区间的对应）、`delivery`（出站规则 `full-axis-receipt-v1` 的规则文本、各区间与两个目标入口的接受结论）。受限或缺源秒在完整轴 WAV 中为零帧占位，但受限 PCM 永不写入；真实全零录音标记为 `silence`，与 `missing`/`restricted` 的零占位可区分。元数据 `audio` 包含 WAV 字节摘要、峰值及帧数，`capture_revision` 表示制作时使用的采集修订；首次签发按草稿请求窗口与当前台账重新汇编（其 `capture_revision` 可能晚于草稿），草稿记录本身不可变。

`target=overlay` 需要整个请求坐标区间（`positions` 压缩后恰为 `[requested]`），返回完整轴文件；`target=listen` 需要非空且整窗连续的已收录、允许外发实音（`holes` 与 `restricted_seconds` 均为空且时间轴单一），中间缺秒或限秒时拒绝并在错误与 `delivery.listen.alternative_windows` 中给出可分别建票的连续秒窗，不拼接两段。已签件可重复读取，重复签发返回同一件；`play`/`get`/`preview`/`issue` 支持 `--wav-out` 原子导出经摘要校验的 WAV。
