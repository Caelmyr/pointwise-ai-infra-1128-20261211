# BayTape · 设备异响录音交接台

## 本机纯 Python

使用 Python 3.11 标准库，从项目根目录直接运行。

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m baytape demo
PYTHONPATH=src python3 -m baytape bench --size 32
PYTHONPATH=src python3 -m baytape fault-replay --seed 23 --size 12
```

`demo` 建立临时台账，导入一段录音，签发 WAV 并经连续监听入口读回。手动工作时使用 `--db` 指定可写位置，每个动作接受 JSON 参数，较长载荷可用 `@文件名`。`get` 和 `play` 支持 `--wav-out`，可把已签件写到指定路径。`catalog` 检查录音覆盖、预览及已签件编号。

```bash
PYTHONPATH=src python3 -m baytape --db ./desk.sqlite serve --host 127.0.0.1 --port 8080
```

`GET /healthz` 检查进程。`GET /routes` 列出业务操作。`POST /api/<动作>` 与 CLI 接受同样的 JSON 对象。接口用于设备台的受控本机环境。字段见 [数据契约](docs/SPEC.md)，模块和事务见 [设计](docs/DESIGN.md)。

## 对时规则

每卷录音内采集钟与站点钟等速，坐标都是整数秒。对每条 `markers` 记录，站点实际时刻落在 `[earliest, latest]`（含两端），因此该标记要求钟差

```text
offset = 站点秒 - 采集机 tick ∈ [earliest - tick, latest - tick]
```

一个能用于出站的钟面必须同时符合这卷的**全部**标记，即可用钟差是所有区间的交集：

- `diagnose` 返回 `status`：`unobserved`（没有标记）、`unique`（交集恰为一个整数，`offset` 即该值）、`ambiguous`（交集含多个整数，仍有多种解释，`feasible_offset` 给出区间和候选数）、`conflict`（交集为空，证据冲突，`outside` 列出互相矛盾的标记）。`resolution.message` 是可直接读给值班员的结论。
- 例如标记 `(tick=18, [18,20])` 与 `(tick=21, [23,29])` 的区间是 `[0,2]` 与 `[2,8]`，交集在端点处为唯一值 **2**（旧的“区间中点再平均”会误报 3）。
- 只有 `unique` 钟面允许生成草稿或签发 WAV。`ambiguous`/`conflict`/无观测时 `draft`、`issue` 会以 422（CLI 退出码 2）拒绝并说明原因；服务不会挑一个猜出来的偏移裁剪声音。`catalog`、`schedule` 仍可返回未映射的源覆盖视图，并带同一个 `clock` 结论。

## 出站规则（full-axis-receipt-v1）

服务对每张票采用一条稳定规则，签发件、`get`、两个 `play` 入口和 `--wav-out` 导出的都是同一条规则下的文件：

1. **完整时间轴**：出站 WAV 严格覆盖请求的站点半开窗口 `[start, stop)`，帧数恒为 `(stop-start)*rate`，WAV 第 `i` 个秒槽对应站点秒 `start+i`。`positions`、`station_frame_ranges`（站点区间 ↔ WAV 帧区间）和逐秒 `timeline`（含 `wav_frames` 与换算后的 `source_frames`）可逐项核对。
2. **只播出“已收录且允许外发”的声音**：每秒状态在 `timeline[].status` 中区分为 `audio`（有实音）、`silence`（条带真实零幅值，`zero_amplitude=true`）、`missing`（该秒没有任何条带，记入 `holes`/`hole_spans`）、`restricted`（落在登记的 `restricted` 站点区间，记入 `restricted_seconds`/`restricted_spans`）。`missing` 与 `restricted` 的秒在完整轴 WAV 中以零帧占位，受限 PCM 绝不会写入文件；真实零幅值与零占位因此能靠清单分开。`available` 是已收录区间（含真实零），`deliverable_ranges` 是已收录且未受限、真正可交接的连续区间。
3. **两个消费入口**：
   - `target=overlay`（要完整时间轴对齐巡检秒表的接收方）：返回完整轴签发件与全部区间清单，整窗坐标不变。**代价**：文件里有零占位秒，接收方必须读 `delivery`/`timeline` 才知道哪些秒有实音；WAV 字节本身不区分真实静音与占位零。
   - `target=listen`（只要连续实音的接收方）：仅当整窗每一秒都已收录且不在限制内、时间轴单一连续时，才返回同一件（真实全零秒算真实录音，不因此拒绝）。窗口中间出现 `missing` 或 `restricted` 秒时**拒绝播放**（HTTP 422 / CLI 非零退出），错误与 `delivery.listen.alternative_windows` 给出可交接的连续秒窗；服务绝不把两段拼成像连续一样的假声音。需要两侧内容时，按各自秒窗分别建票，例如中间 `[22,23)` 受限，就分别签发 `[20,22)` 与 `[23,25)`，两张票对两个入口都正常。
   - 正常、完整、无限制的秒窗（含原有 demo 窗）对 `overlay` 和 `listen` 返回完全相同的签发件。
4. 资产里的 `delivery` 块写明规则名 `full-axis-receipt-v1`、规则全文、各区间和两个入口当时是否可用；`receipts` 还返回 `outbound_rule` 与两个消费端能力画像。

## 草稿、补录与首次签发

- `draft` 生成的是**冻结快照**：之后任何补录都不会改写它；`preview` 永远按原草稿读回（可配 `--wav-out` 导出当时的预览 WAV 供值班员核对）。重复 `draft` 同票号默认冲突，显式 `refresh=true` 才重建草稿。
- 第一次 `issue` 不照抄旧草稿，而是取该草稿的请求窗口、用**当前台账**（最新条带修订、同一卷不变的标记与限制）重新汇编，因此预览之后补到台账的秒带会进入首次签发；签发资产的 `capture_revision` 是制作时的采集修订（晚于草稿修订即证明补录已纳入）。
- 已签发件不可变：重复 `issue` 返回同一件，`get`/`play`/`waveform` 校验 WAV 摘要与帧数；SQLite WAL 台账可被新进程（CLI、HTTP、测试）跨进程按原件读回，`receipts` 列出票号、请求范围、修订和摘要。

回归覆盖见 `tests/test_gsb_chain.py`（含 18/21 对时、三种证据状态、限制中秒与两侧分窗、真实零/缺源区分，以及“预览→补录 22 秒带→首签→原预览核对→跨进程读回旧票”的 CLI  subprocess 端到端）。

## 可选 Docker Compose

`docker compose up --build` 启动单个 `app`，本机 23070 转发到容器 8080，录音台账在 Docker 卷内。
