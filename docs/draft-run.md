# M2：运行 Workflow 草稿并解析事件

`draft run` 调用官方 `difyctl test console_app workflow … --stream`。
它复用 **difyctl** 的登录和当前工作区，不读 `dify-workflow remote login` 的会话。
仅支持 Workflow 草稿；不上传、不发布、不删除应用。运行草稿本身会执行草稿配置的模型和工具，请只传入你有权限运行的测试应用。

## 运行

在已登录的 Dify 1.21.0 测试工作区中，启用 Service API，使用 Editor 或更高权限：

```text
difyctl version
difyctl help test.console_app.workflow
dify-workflow draft run --app-id WORKFLOW_DRAFT_ID --inputs inputs.json
```

`--inputs` 是 JSON 对象文件；不传即用 `{}`。可用 `--difyctl` 指定官方客户端路径，
`--timeout` 设置本地等待时间。超时不会保证 Dify 服务器停止运行。
1.13.3 未验证支持此接口；如果当前工作区目录未暴露该命令，不要改用已发布应用的运行接口。

也可以分析不带 `--only` 的已录制 NDJSON：

```text
dify-workflow draft summarize events.ndjson
```

两条命令都输出 JSON。返回码 0 表示工作流成功，1 表示工作流失败、暂停、不完整或解析失败。
`visited` 按启动事件保留重复访问，`completed` 按成功完成的节点事件保留重复访问。
循环、迭代容器有独立启动事件，因此容器不一定同时出现在 `completed`。
`loop_count` 按循环节点 ID 加总完成的循环体次数，取自 1.21.0 的
`loop_completed.data.execution_metadata.loop_duration_map`。未完成或缺少该字段时返回 `null`。
不能把 `steps` 当实跑次数（提前退出时也可能给上限），也不能单数 `loop_next`（不含第一次）。
`outputs` 和 `errors` 可能含运行数据，只在合适的工作区运行和保存；不用真实客户输入跑样例。
Human Input 暂停在这里算未完成；该命令不负责恢复。

## 不调用模型的循环回归

1. 从仓库根目录运行 `python tests/fixtures/draft_loop/smoke.py prepare m2-scratch`，
   会生成两个副本和 `inputs.json`，不修改原来的 DSL。
2. 在一次性 Dify 1.21.0 测试工作区中，将 `early.yml` 和 `wrong-stop.yml` 分别导入成新草稿。
   生成器保留源 DSL 0.6.0；如果目标实例不接受导入，请在 1.21.0 原生重建同一工作流，
   不要只改文件版本号。代码节点需要测试实例的 Dify Sandbox，但不需要模型供应商。
3. 对两个草稿分别运行以下命令（PowerShell 用 `Out-File -Encoding utf8` 也可）：

```text
dify-workflow draft run --app-id EARLY_ID --inputs m2-scratch/inputs.json > early.json
dify-workflow draft run --app-id WRONG_STOP_ID --inputs m2-scratch/inputs.json > wrong-stop.json
python tests/fixtures/draft_loop/smoke.py check early.json
python tests/fixtures/draft_loop/smoke.py check wrong-stop.json
```

验收：正常草稿应通过，恰好一次 `judge`、一次循环体且结果精确匹配；
错误草稿应**成功执行工作流但未通过同一验收**，报告 5 次而不是 1 次。
错误草稿只把退出目标改为 `never-stop`。不能用初值 `continue` 当错误目标，
否则 Graphon 会在执行第一轮之前退出，测不到跑满上限的情形。

已用按 1.21.0 事件结构构造的 NDJSON 测试上述验收。另用官方 difyctl 1.21.0 连本地模拟服务，
验证了草稿路径、输入 JSON、事件流和两套验收结果。
尚未在真实 Dify 1.21.0 实例上导入或运行这两个草稿。

### 用同一版真实执行引擎验算

Dify 1.21.0 在 `api/pyproject.toml` 锁定 Graphon 0.9.0 的提交
`58e5c313c8518b25d7db353c0a3262eebfb00186`。先生成上面的两个草稿。
以下从本仓库根目录运行；需要 Git、uv 和独立的临时引擎目录：

```sh
git clone https://github.com/langgenius/graphon.git ../graphon-m2
git -C ../graphon-m2 checkout 58e5c313c8518b25d7db353c0a3262eebfb00186
uv sync --directory ../graphon-m2 --frozen --no-dev
../graphon-m2/.venv/bin/python tests/fixtures/draft_loop/engine_check.py m2-scratch
```

Windows 下最后一行的解释器改用 `..\graphon-m2\.venv\Scripts\python.exe`。
实测两份 DSL 均成功结束；正常草稿的 judge 和循环体都是 1 次，错误草稿都是
5 次，输出均恰好 501 个 x。这里使用真实的 DSL 解析、图调度、赋值和循环判断；
只有两段固定的代码节点在本地代替 Sandbox 执行。没有验证 Console 导入、鉴权、
Sandbox 网络和真实 HTTP 事件流。

### 一条命令同时验收两个真实草稿

只在**一次性本地** 1.21.0 实例运行。按上文将刚生成的两份 YAML 导入为两个独立草稿；
不要传生产应用，不要编辑或发布草稿。先在本机完成 difyctl 的测试工作区登录，
将 `DIFY_SERVER` 设为数字回环地址上的实际服务（如 PowerShell：
`$env:DIFY_SERVER='http://127.0.0.1:8080'`，端口按实际值）。
从已经安装本项目的 Python 环境，在仓库根目录执行：

```text
python -m tests.fixtures.draft_loop.live_check --early-id EARLY_ID --wrong-id WRONG_STOP_ID
```

可传 `--difyctl` 指定官方二进制。脚本会先核实两端版本、两个草稿的 ID、
生成时的名称及应用类型，再以合成输入运行两次；不创建、覆盖、发布或删除应用。
两个执行都必须成功、无错误且精确返回 501 个 x；只有分别观测到 1 / 5 次 judge
和循环体才通过。连接失败、错误输出、相同 ID 和工作流暂停都不能算检出了错误条件。
这项 M2 验收独立于由 `DIFY_REMOTE_E2E=1` 控制的 Console 登录/推送/拉取测试。
