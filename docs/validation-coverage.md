# DSL 校验覆盖对照表

本文档详细对比 CLI 工具 `dify-workflow validate` 命令与 Dify 官方导入/运行时校验的覆盖范围。

## 1. 校验架构概述

### Dify 官方的三层校验

| 层级 | 时机 | 覆盖范围 | CLI 是否覆盖 |
|------|------|---------|-------------|
| **导入校验** | DSL 文件导入时 (`app_dsl_service.py`) | YAML 解析、版本检查、app 字段、环境变量、HumanInput 深度校验 | ✅ 全部覆盖 |
| **图结构校验** | 工作流保存时 (`workflow_service.py`) | Start/trigger 互斥、HumanInput Pydantic 校验 | ✅ 全部覆盖 + 额外检查 |
| **运行时校验** | 节点构造时 (graphon `Node.validate_node_data()`) | 每种节点的 Pydantic model_validate | ✅ 等效覆盖 |
| **前端渲染校验** | 前端 React 组件渲染时 (`nodes/*/node.tsx`, `initialNodes()`) | 组件直接解构 node.data 属性，缺失即白屏 | ✅ `frontend_validator.py` |
| **发布检查清单** | 前端 `use-checklist.ts` hook | 节点配置完整性 + 变量引用有效性 | ✅ `checklist_validator.py` |
| **静态逻辑检查** | Dify 不提供，部分问题在运行时才报错 | 分支、数据流、类型、循环、代码返回值 | ✅ `logic_checks/`，见第 7 节 |
| **model_config 校验** | 各 ConfigManager 链 (`ModelConfigManager` 等) | chat/agent/completion 模式的 model_config 字段 | ✅ `model_config_validators/` |

### CLI 额外提供（Dify 不检查的）

| 检查项 | CLI 命令 | 说明 |
|--------|---------|------|
| 重复节点 ID | `validate` | Dify 导入时不检查 |
| 自环边检测 | `validate` | Dify 导入时不检查 |
| 重复边 ID | `validate` | Dify 导入时不检查 |
| 连通性分析（孤立节点） | `validate` | Dify 导入时不检查 |
| Start/End 节点存在性 | `validate` | Dify 导入时不检查 |
| 节点标题缺失 | `validate` | Dify 导入时不检查 |
| Chatflow Answer 节点检查 | `validate` | Dify 导入时不检查 |
| 前端崩溃预防 (16 种节点) | `validate` | 前端不校验字段完整性，缺失即白屏 |
| 发布检查清单 (17 种节点) | `validate` / `checklist` | 节点配置完整性 + 跨节点变量引用验证 |
| 静态逻辑检查 (8 类规则) | `validate` | 分支、工具参数、类型、循环、代码返回值等，见第 7 节 |

---

## 2. 导入层校验对照

### app_dsl_service.py 检查项

| # | Dify 检查项 | Dify 代码位置 | CLI 状态 | 说明 |
|---|-----------|------------|---------|------|
| 1 | YAML 解析正确性 | `app_dsl_service.py:202` | ✅ | 加载时自动检查 |
| 2 | 数据必须为 dict | `app_dsl_service.py:203` | ✅ | Pydantic 模型加载 |
| 3 | `version` 类型必须为 str | `app_dsl_service.py:216` | ✅ | `validate_dsl_metadata()` |
| 4 | 版本兼容性检查 (semver) | `app_dsl_service.py:83-101` | ✅ | 版本高于 0.6.0 会警告 |
| 5 | `app` section 存在 | `app_dsl_service.py:221` | ✅ | 顶层校验 |
| 6 | `app.mode` 有效性 | `app_dsl_service.py:436` | ✅ | AppMode 枚举 |
| 7 | `icon_type` 枚举 (emoji/image/link) | `app_dsl_service.py:442` | ✅ | `validate_dsl_metadata()` |
| 8 | workflow/advanced-chat 需要 `workflow` 字段 | `app_dsl_service.py:498` | ✅ | 模式校验 |
| 9 | chat/agent/completion 需要 `model_config` | `app_dsl_service.py:529` | ✅ | 模式校验 |
| 10 | `environment_variables` name/value_type 校验 | `variable_factory.py:59-79` | ✅ | `validate_dsl_metadata()` |
| 11 | `conversation_variables` name/value_type | `variable_factory.py:53` | ✅ | `validate_dsl_metadata()` |
| 12 | 目标应用必须为 workflow/advanced-chat（覆盖导入） | `app_dsl_service.py:244` | ⬜ | 服务端限制，CLI 无需 |
| 13 | URL 导入 max 10MB | `app_dsl_service.py:172` | ⬜ | 服务端限制 |
| 14 | 加密 dataset_ids 解密 | `app_dsl_service.py:513` | ⬜ | 需要 AES key |
| 15 | `PluginDependency.model_validate()` | `app_dsl_service.py:282` | ⬜ | 大多数 DSL 无依赖 |

### workflow_service.py 检查项

| # | Dify 检查项 | Dify 代码位置 | CLI 状态 | 说明 |
|---|-----------|------------|---------|------|
| 16 | 空图允许通过 | `workflow_service.py:1397` | ✅ | |
| 17 | Start + trigger 不共存 | `workflow_service.py:1411` | ✅ | |
| 18 | HumanInput Pydantic 深度校验 | `workflow_service.py:1431` | ✅ | 含 delivery_methods UUID、inputs output_variable_name 等 |
| 19 | Features 结构校验 (file_upload 等) | `workflow_service.py:265` | ⬜ | 依赖 ConfigManager 类 |
| 20 | LLM model provider/credentials 校验 | `workflow_service.py:478` | ⬜ | 需要服务端 provider 列表 |
| 21 | Tool credentials 策略校验 | `workflow_service.py:398` | ⬜ | 需要 DB |
| 22 | Billboard 触发节点数限制 | `workflow_service.py:375` | ⬜ | 服务端计费限制 |

> ⬜ = 服务端专属功能，CLI 作为本地工具无需实现

---

## 3. 节点数据校验对照（运行时层）

### 全节点覆盖状态

| 节点类型 | 必填字段校验 | 枚举值校验 | 深度 validator | CLI 状态 |
|---------|------------|----------|---------------|---------|
| **start** | variables | VariableEntityType | 去重 | ✅ |
| **end** | outputs | — | — | ✅ |
| **answer** | answer | — | — | ✅ |
| **llm** | model；没有 `memory` 时还需要 prompt_template | — | context 存在 | ✅ |
| **code** | code, code_language, variables, outputs | python3/javascript, `def main()`/`function main()` 函数签名, 参数匹配 variables, outputs dict 结构, Output.type ∈ _ALLOWED_OUTPUT_FROM_CODE | ✅ |
| **if-else** | cases | — | — | ✅ |
| **template-transform** | template | — | — | ✅ |
| **http-request** | url, method | method 枚举 | authorization.type/config, body.type | ✅ |
| **tool** | provider_id, tool_name | provider_type 枚举 | tool_configurations 类型, tool_parameters type/value 交叉校验 | ✅ |
| **knowledge-retrieval** | dataset_ids | — | — | ✅ |
| **question-classifier** | model, classes | — | query_variable_selector | ✅ |
| **parameter-extractor** | model, query, parameters | reasoning_mode | ParameterConfig.name 非空/非保留, type ∈ _VALID_PARAMETER_TYPES | ✅ |
| **variable-aggregator** | output_type | — | — | ✅ |
| **assigner** (v1) | assigned_variable_selector, write_mode, input_variable_selector | write_mode 枚举 | — | ✅ |
| **assigner** (v2) | — | — | — | ✅ |
| **list-operator** | filter_by, order_by, limit | — | — | ✅ |
| **iteration** | iterator_selector, output_selector | — | — | ✅ |
| **loop** | loop_count, break_conditions | logical_operator | loop_variables[].var_type ∈ _VALID_VAR_TYPE | ✅ |
| **agent** | strategy_provider/name/label | — | agent_parameters | ✅ |
| **document-extractor** | variable_selector | — | — | ✅ |
| **human-input** | — | timeout_unit, button_style | inputs[].output_variable_name 必填/去重, delivery_methods[].id UUID, user_actions[].id 标识符/去重, default.selector 长度, email config | ✅ |
| **knowledge-index** | — | — | — | ✅ |
| **datasource** | plugin_id, provider_name, provider_type | — | — | ✅ |
| **trigger-webhook** | — | — | — | ✅ |
| **trigger-schedule** | — | — | — | ✅ |
| **trigger-plugin** | plugin_id, provider_id, event_name | — | — | ✅ |

### 通用 BaseNodeData 校验（适用于所有节点）

| 字段 | 校验内容 | CLI 状态 |
|------|---------|---------|
| `error_strategy` | 必须为 `"fail-branch"` 或 `"default-value"` | ✅ |
| `default_value[].type` | 必须为 string/number/object/array[number]/array[string]/array[object]/array[file] | ✅ |
| `default_value[].key` | 必填 | ✅ |
| `default_value[].value` | 类型必须与声明的 type 匹配（数字/字典/数组等） | ✅ |

---

## 4. 详细校验规则参考

### 4.1 HumanInput 节点（Dify 唯一导入时校验的节点）

```
inputs[]:
  ├── type         → 必须为 "text_input" 或 "paragraph"
  ├── output_variable_name → 必填，不可重复
  └── default:
      ├── type     → "variable" 或 "constant"
      └── selector → type=variable 时长度 ≥ 2

user_actions[]:
  ├── id           → 必填，≤20 字符，标识符格式 ^[A-Za-z_][A-Za-z0-9_]*$，不可重复
  ├── title        → ≤20 字符（警告）
  └── button_style → primary/default/accent/ghost

delivery_methods[]:
  ├── id           → 必须为有效 UUID
  ├── type         → "webapp" 或 "email"
  └── config       → email 类型需含 recipients/subject/body

timeout_unit       → "hour" 或 "day"
```

### 4.2 ParameterExtractor 参数校验

```
parameters[]:
  ├── name → 必填，不可为 "__reason" 或 "__is_success"
  └── type → string/number/boolean/bool/select/array[string]/array[number]/array[object]/array[boolean]
```

### 4.3 HTTP Request 校验

```
authorization:
  ├── type   → "no-auth" 或 "api-key"
  └── config → api-key 时必须为 dict
      └── config.type → "basic"/"bearer"/"custom"

body:
  └── type → none/form-data/x-www-form-urlencoded/raw-text/json/binary
```

### 4.4 Tool 节点校验

```
provider_type       → plugin/builtin/workflow/api/app/dataset-retrieval/mcp
tool_configurations → 必须为 dict，值为以下两种之一：
  ├── 标量           → str/int/float/bool（旧格式）
  └── {type, value} → tool_node_version 2 的格式，规则同 tool_parameters
tool_parameters:
  ├── type  → "mixed"/"variable"/"constant"
  └── value → mixed→str, variable→list[str], constant→scalar/dict/list
```

### 4.5 Code 节点输出类型

```
outputs.{name}.type → string/number/object/boolean/array[string]/array[number]/array[object]/array[boolean]
```

### 4.6 Loop 变量类型

```
loop_variables[].var_type → string/number/object/boolean/array[string]/array[number]/array[object]/array[boolean]
```

### 4.7 发布检查清单中容易误判的规则

以下规则以 Dify 前端的 `checkValid` 和运行时为准，避免把合法内容报为错误：

| 内容 | 规则 |
|------|------|
| 节点输出 | 由 `node_outputs.py` 统一提供，检查清单和静态逻辑检查共用。包括变量聚合器的分组名、LLM 的 `structured_output`（需要 `structured_output_enabled: true`），以及设置 `error_strategy` 后的 `error_message` / `error_type` |
| 工具和 Agent 的自定义输出 | 由插件声明，文件中不一定有，引用未知名称时只报警告。节点带有 `output_schema` 时，其中的名称视为已知 |
| LLM 提示词 | 节点有 `memory` 时可以为空，Dify 会发送用户的消息。支持 `jinja2_text`，以及 completion 模型的单个 `{text}` 格式 |
| LLM 记忆 | Dify 只看 `memory` 是否存在。`memory.enabled: false` 是本工具自己的写法，校验时视为未启用 |
| assigner v1 | 没有 `version` 或 `version: '1'` 时不需要 `items`，改为检查 `assigned_variable_selector` 和 `input_variable_selector` |
| 条件的值 | `false` 是有效的值；`exists` / `not exists` 不需要值；文件条件检查 `sub_variable_condition` 中的值 |

`models.py` 的所有子模型都保留未声明的字段，保存文件时不会丢失，例如 `jinja2_text`、`retry_enabled`、`allowed_file_types`。值为 `null` 的字段仍会省略。

Dify 自带示例中只有 `basic_chatflow.yml` 仍报错误：它的 `model.provider` 为空，Dify 前端同样不允许发布。

---

## 4.8 model_config 校验（chat / agent-chat / completion 模式）

chat / agent-chat / completion 三种模式不使用 graph，而是基于 `model_config` 配置。
CLI 通过 `model_config_validators/` 包提供 6 个共享校验模块，对齐 Dify 后端 ConfigManager 链。

### 共享校验模块

| 模块 | 对应 Dify ConfigManager | 校验内容 |
|------|------------------------|---------|
| `model_validator.py` | `ModelConfigManager` | model 必须为 dict，provider/name/mode 非空，completion_params 为 dict，stop ≤ 4 项 |
| `variables_validator.py` | `UserInputFormConfigManager` | user_input_form 类型校验、label 必填、variable 正则 `^(?!\d)[\w\u4e00-\u9fff…]+$`、max_length ≤ 100、唯一性、select options/default |
| `prompt_validator.py` | `PromptTemplateConfigManager` | prompt_type 枚举 (simple/advanced)、pre_prompt 非空、chat_prompt_config ≤ 10 条消息、role 校验 |
| `dataset_validator.py` | `DatasetConfigManager` | retrieval_model 枚举、dataset_ids UUID 格式、completion 模式 dataset_query_variable 必填 |
| `agent_mode_validator.py` | `AgentChatAppConfigManager` | enabled 为 bool、strategy 枚举 (router/react-router/react/function_call)、tool 字段必填、tool_parameters 为 dict |
| `features_validator.py` | `FileUploadConfigManager` 等 | feature enabled 为 bool、sensitive_word_avoidance type 必填、模式相关功能适用性警告 |

### 模式专属校验

| 模式 | 校验器 | 额外规则 |
|------|--------|---------|
| **chat** | `chat/validator.py` | opening_statement 类型、suggested_questions 类型、agent_mode 启用时警告 |
| **agent-chat** | `agent/validator.py` | agent_mode.enabled 必须为 true、无 tools 时警告 |
| **completion** | `completion/validator.py` | dataset_query_variable 必填、opening_statement/SQA/STT 不适用警告、无 user_input_form 警告 |

### 顶层一致性检查 (validator.py)

| 检查项 | 说明 |
|--------|------|
| workflow/chatflow 需要 graph | `workflow.nodes` 非空 |
| workflow/chatflow 有 model_config 时警告 | 冗余字段 |
| chat/agent/completion 需要 model_config | 缺失即报错 |

---

## 5. 不覆盖项及原因

以下检查项属于 Dify 服务端专属功能，CLI 作为独立本地工具无需实现：

| 检查项 | 原因 |
|--------|------|
| LLM model provider 是否存在 | 需要服务端 provider 注册表 |
| LLM model credentials 有效 | 需要 DB 存储的密钥 |
| Tool credentials 策略 | 需要 workspace 配置 |
| Dataset ID 解密 | 需要 AES key + tenant_id |
| Billboard 节点数限制 | 计费系统限制 |
| 覆盖导入目标 app 类型检查 | 服务端 API 限制 |
| URL 导入大小限制 | 服务端网络限制 |
| PluginDependency model_validate | 绝大多数 DSL 无 dependencies |

---

## 6. 前端崩溃预防校验（`frontend_validator.py`）

Dify 前端不校验节点 data 字段完整性，组件直接解构并访问深层属性。字段缺失时 React 崩溃白屏。
CLI 通过 `frontend_validator.py` 模块在生成阶段拦截这些问题。

详细分析见 `docs/dify-dsl研究/前端DSL校验与崩溃分析.md`。

### 崩溃风险等级

| 等级 | 节点类型 | 缺失字段 | 崩溃位置 |
|------|---------|----------|---------|
| CRITICAL | start | `variables` | `start/node.tsx`: `variables.length` |
| CRITICAL | if-else | `cases` | `initialNodes()` + `if-else/node.tsx`: `cases.map()` |
| CRITICAL | llm | `model` | `initialNodes()`: `data.model.provider` |
| CRITICAL | question-classifier | `model` / `classes` | `initialNodes()` + `node.tsx` |
| CRITICAL | parameter-extractor | `model` | `initialNodes()`: `data.model.provider` |
| HIGH | human-input | `delivery_methods` / `user_actions` | `node.tsx`: `.length` |
| HIGH | tool | `tool_configurations[key].value` 格式 | `tool/node.tsx` |
| HIGH | variable-assigner | `advanced_settings.groups` | `node.tsx`: `groups.map()` |
| MODERATE | list-operator | `filter_by.conditions` 类型 | `panel.tsx`: `conditions[0]` |
| LOW | answer / http-request / code / knowledge-retrieval | — | 安全（有 null 保护） |

### 校验覆盖

| 节点类型 | 校验内容 | CLI 状态 |
|---------|---------|---------|
| start | `variables` 必须是数组 | ✅ |
| if-else | `cases` 非空数组 + 每个 case 有 `case_id` 和 `conditions` | ✅ |
| llm | `model` 对象存在 + `provider` 非空 | ✅ |
| question-classifier | `model` 对象 + `classes` 数组 + 每项有 `id` | ✅ |
| parameter-extractor | `model` 对象存在 | ✅ |
| human-input | `delivery_methods` 和 `user_actions` 是数组 | ✅ |
| tool | v2 版本 `tool_configurations` 值包含 `value` 字段 | ✅ |
| variable-assigner | `group_enabled=true` 时 `groups` 是数组 | ✅ |
| list-operator | `filter_by.conditions` 是数组 | ✅ |
| iteration | `is_parallel` 是布尔值 | ✅ |

---

## 7. 静态逻辑检查（`logic_checks/`）

前面的校验只保证文件能导入、节点能启动。`validate` 还会检查控制流和数据流是否合理，不需要连接 Dify。
规则依据 graphon 0.1.2（Dify 1.13.3 使用的运行时）的源码和 Dify 前端编写。**运行时必定失败或必定不生效的问题报错误，其余报警告。**

| 规则 | 模块 | 级别 | 检查内容 |
|------|------|------|---------|
| 分支连线 | `branch_edges.py` | 错误 | if-else、question-classifier、human-input 和 `fail-branch` 的出边，`sourceHandle` 必须是真实分支；分支 ID 不可重复；未设置 `error_strategy: fail-branch` 的节点不能使用 `fail-branch` |
| 分支无后续 | `branch_edges.py` | 警告 | 分支没有连接后续节点；非分支节点使用了 `source` 以外的 `sourceHandle` |
| 工具参数引用 | `tool_references.py` | 错误 | `tool_parameters` 和 `tool_configurations` 引用的节点、输出、环境变量和会话变量必须存在，且节点在上游。引用插件自定义输出时为警告 |
| 变量类型 | `variable_usage.py` | 错误 | 条件运算符与变量类型匹配、运算符受支持（例如 `>=` 应写成 `≥`）、数字与数字比较；iteration、list-operator、document-extractor 的输入类型；assigner 的操作类型。类型仅由前端声明时为警告 |
| 分支变量 | `branch_variables.py` | 警告 | 节点可能在变量尚未产生的路径上运行，包括失败分支和循环跳出条件 |
| 循环跳出条件 | `loop_conditions.py` | 错误 | 条件两侧依赖的变量中，至少有一个在循环内有节点更新。仍有其他条件会变化或有 loop-end 节点时为警告 |
| 代码返回值 | `code_outputs.py` | 错误 | `main` 返回的字段与 `outputs` 完全一致（Dify 同样拒绝多余字段）、必须返回 dict、Python 语法。JavaScript 为警告 |
| 未使用的变量 | `unused_variables.py` | 警告 | 开始节点的输入，或 LLM、代码、模板等只产生数据的节点，其输出从未被引用 |
| 并行写入 | `parallel_writes.py` | 警告 | 可能同时运行的 assigner 写入同一变量；并行迭代中写入外部变量 |

为了避免误报，以下情况不提示：

- 循环或迭代内没有连接后续节点的 ELSE 分支，它表示结束本轮。
- variable-aggregator 引用可能不存在的变量，它会取第一个存在的值。
- End 节点分别列出各分支的结果，未运行的分支输出 `null`。仅当某条路径上所有结果都不存在时才提示。
- 代码返回值无法静态确定，例如 `return build(x)`、`{**x}`，或 JavaScript 中有多个 `return`。
- 工具、HTTP、Agent 等可能有副作用的节点，其输出未被使用。

已知限制：

- 两个 if-else 判断同一个条件时，工具不知道它们的结果相关，可能多报"分支变量"警告。
- 工具参数以外的引用仍由 `checklist_validator.py` 检查，尚未覆盖 variable-aggregator、Agent 和 Jinja 变量等字段。
- 图中有环，或单个范围内不同的运行状态超过 5000 种时，跳过"分支变量"和"并行写入"检查。

---

## 8. 测试覆盖

### 静态逻辑检查（`tests/test_logic_*.py`）

| 文件 | 覆盖内容 |
|------|---------|
| `test_logic_branches.py` | 分支连线、分支变量、循环跳出条件、并行写入的正确和错误样例 |
| `test_logic_variables.py` | 工具参数引用、变量类型、未使用变量的正确和错误样例 |
| `test_logic_code_outputs.py` | Python 和 JavaScript 返回值，含无法确定时不误报的样例 |
| `test_logic_editor.py` | 用编辑命令创建的工作流与重新加载后的检查结果一致 |
| `test_logic_examples.py` | 仓库示例和 Dify 自带示例（本地有 `dify-test` 时）没有误报；错误的数据类型不会导致崩溃 |

### 误报回归

| 文件 | 覆盖内容 |
|------|---------|
| `test_false_positives.py` | 第 4.7 节的每条规则：合法写法不报错，相近的错误写法仍会报告 |
| `test_round_trip.py` | 加载再保存后字段不丢失 |
| `test_node_outputs.py` | 各类节点的输出名称 |

### 后端 schema 校验（`tests/test_node_data_validator.py`，69 个测试）

| 测试类 | 数量 | 覆盖内容 |
|--------|------|---------|
| TestHumanInputValidation | 17 | output_variable_name、UUID、标识符、去重、枚举值、email config、组合错误 |
| TestHumanInputSelectorValidation | 3 | FormInputDefault selector 长度校验 |
| TestLLMValidation | 2 | model 必填 |
| TestCodeValidation | 9 | code_language 枚举、def main 签名、function main 签名、参数-变量匹配、output type 合法性 |
| TestCodeOutputTypeValidation | 2 | 输出类型枚举 |
| TestHTTPRequestValidation | 2 | method、URL |
| TestHTTPRequestAuthValidation | 7 | auth type、config、body type |
| TestToolValidation | 5 | provider_type、tool_parameters type/value 交叉校验 |
| TestParameterExtractorValidation | 5 | reasoning_mode、name 保留/空、type 枚举 |
| TestVariableAssignerValidation | 1 | write_mode 枚举 |
| TestLoopValidation | 2 | logical_operator、var_type |
| TestBaseNodeDataValidation | 7 | error_strategy、default_value 类型校验 |
| TestDSLMetadataValidation | 5 | icon_type、版本兼容、env/conv 变量 |
| 其他 | 9 | End/Answer/QuestionClassifier/Start/NoValidation |

### 前端崩溃预防校验（`tests/test_frontend_validator.py`，43 个测试）

| 测试类 | 数量 | 覆盖内容 |
|--------|------|---------|
| TestFeStartNode | 3 | 缺 variables 崩溃、空数组合法、有变量合法 |
| TestFeIfElseNode | 5 | 缺 cases 崩溃、旧格式兼容、conditions/case_id 校验、完整合法 |
| TestFeLLMNode | 3 | 缺 model 崩溃、空 provider 警告、完整合法 |
| TestFeQuestionClassifierNode | 4 | 缺 model/classes 崩溃、classes 缺 id、完整合法 |
| TestFeParameterExtractorNode | 2 | 缺 model 崩溃、有 model 合法 |
| TestFeHumanInputNode | 5 | 缺 delivery_methods/user_actions 崩溃、非数组检测、空数组合法 |
| TestFeToolNode | 3 | v2 缺 value 警告、有 value 合法、无配置合法 |
| TestFeVariableAssignerNode | 4 | group_enabled 缺 groups/非数组崩溃、有 groups 合法、无设置合法 |
| TestFeCodeNode | 2 | None 合法、空数组合法 |
| TestFeListOperatorNode | 2 | conditions 非数组崩溃、数组合法 |
| TestFeSafeNodes | 4 | end/answer/http-request/knowledge-retrieval 无错误 |
| TestFeUnregisteredNodes | 3 | template-transform/document-extractor/agent 无错误 |
| TestFeIterationNode | 3 | is_parallel 非布尔警告、布尔合法、loop 空返回 |

### model_config 校验（`tests/test_model_config_validators.py`，60 个测试）

| 测试类 | 数量 | 覆盖内容 |
|--------|------|---------|
| TestModelValidator | 9 | model 缺失/非 dict、provider/name/mode 空、completion_params 类型、stop 超限 |
| TestVariablesValidator | 15 | 非列表、非法 type key、label 缺失、variable 格式、max_length 超限、重复 variable、select 选项/default |
| TestPromptValidator | 12 | prompt_type 枚举、pre_prompt 空、chat_prompt_config 消息数/role、completion_prompt_config |
| TestDatasetValidator | 8 | retrieval_model 枚举、dataset_ids UUID、completion 模式 query_variable、空配置 |
| TestAgentModeValidator | 10 | enabled 类型、strategy 枚举、tools 列表/dict、tool 字段必填、tool_parameters 类型、legacy 跳过 |
| TestFeaturesValidator | 6 | enabled 非 bool、sensitive_word_avoidance type、模式特定功能警告 |

### 模式集成校验（`tests/test_mode_validation_integration.py`，23 个测试）

| 测试类 | 数量 | 覆盖内容 |
|--------|------|---------|
| TestValidFixtures | 3 | chat/agent/completion 有效 YAML 通过校验 |
| TestModeStructureConsistency | 2 | config 模式缺 model_config 报错、workflow 含 model_config 警告 |
| TestChatValidation | 5 | model provider 缺失、prompt_type 非法、variable 格式、agent 启用警告、stop 超限 |
| TestAgentValidation | 6 | 有效 agent、disabled 报错、无 tools 警告、strategy 非法、tool 字段缺失、strategy 枚举全覆盖 |
| TestCompletionValidation | 7 | 有效 completion、opening_statement/SQA/STT 警告、dataset_query_variable、无 user_input_form 警告 |
