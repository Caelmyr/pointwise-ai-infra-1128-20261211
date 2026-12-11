# BayTape 数据契约

标识由 ASCII 字母、数字、点、下划线和短横线组成，首位为字母或数字，最长 64。每个动作带 `tape`。站点时间坐标为有符号整数秒。所有 `window` 和 `restricted` 按 `[start, stop)` 计。`earliest` 和 `latest` 都是同一标记的可含端点站点时间。录音机整秒与源帧坐标之间按 `rate` 换算。两台钟在一条录音内的步长相同。

| 动作 | 额外输入 | 返回结果 |
|---|---|---|
| `register` | `rate`、`markers`、`restricted` | 录音编号和初始采集修订 |
| `append` | `strip` 物件含 `start`、`samples` | 片段计数、当前采集修订和是否改变内容 |
| `diagnose` | 无 | 当前偏移、观测数、各标记区间、相邻标记间隔 |
| `catalog` | 无 | 源时间覆盖、站点时间覆盖、草稿及已签发编号 |
| `schedule` | `window` | 对给定范围内可交接及受限范围的排班视图 |
| `levels` | `window` | 本机查看逐秒输入峰谷和原始帧范围 |
| `draft` | `ticket`、`window`、可选 `refresh` | 草稿描述和 WAV |
| `preview` | `ticket` | 原草稿 |
| `issue` | `ticket` | 已签发件 |
| `get` | `ticket` | 已签发件的 WAV 与摘要 |
| `receipts` | 无 | 该卷已签件的请求范围、修订和摘要索引 |
| `waveform` | `ticket`、`frame_start`、`frame_stop`、`bucket_frames` | 已签件的选定帧范围波形桶 |
| `play` | `ticket`、`target` | 消费端接受的已签发件 |

`markers` 中每条含名称 `name`、录音机秒 `tick`、站点秒 `earliest` 和 `latest`。`strip.start` 是录音机帧号，`samples` 是 signed-16 位 PCM。单声道片段按整数秒对齐；重发同内容不增加修订，覆盖冲突拒绝。零幅值可以是真实录音。

`positions` 给出 WAV 的逐秒坐标，`holes` 标识这些坐标中未取得源声音的位置。`available` 和 `hole_spans` 给出对应闭开区间。元数据 `audio` 包含 WAV 字节摘要、峰值及帧数，`capture_revision` 表示制作时使用的采集修订。`target=overlay` 需要整个请求坐标区间，`target=listen` 需要非空连续实音。已签件可重复读取，重复签发返回同一件。
