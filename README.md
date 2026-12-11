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

## 可选 Docker Compose

`docker compose up --build` 启动单个 `app`，本机 23070 转发到容器 8080，录音台账在 Docker 卷内。
