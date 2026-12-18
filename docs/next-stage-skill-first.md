# 下一阶段：模型直接写 DSL，工具负责兜底

> 状态：规划中（2026-12-18）。整体方向见 [路线图](roadmap.md)。

## 背景

模型能力已经足够强，不需要用一条条 `edit add-node` / `edit add-edge` 命令来约束它。
只要了解 Dify DSL 的规则，模型就能直接写出 YAML。逐条敲命令反而更慢，也更难看到全局。

因此职责重新划分为：

| 角色 | 负责 |
|------|------|
| **Skill** | 告诉模型 DSL 的结构、节点字段、变量引用和编写规则 |
| **模型** | 直接编写、修改 YAML，只关心语义部分 |
| **CLI** | 兜底：自动补全与修复、校验、排版 |

## 目标流程

```bash
# 1. 模型根据 skill 直接编写 workflow.yaml
# 2. 补全画布信息并排版
dify-workflow layout -f workflow.yaml
# 3. 校验；有错误则由模型修改 YAML，再回到第 2 步
dify-workflow validate workflow.yaml -j
dify-workflow checklist workflow.yaml -j
```

### 模型写什么，工具补什么

| 模型必须写 | `layout` 自动补全 |
|------------|-------------------|
| 节点 `id`、`data.type`、`data.title` 及业务字段 | `position`、`positionAbsolute`、`width`、`height` |
| 边的 `source`、`target`，分支节点的 `sourceHandle` | 边的 `id`、`type`、`sourceType`、`targetType`、`zIndex` |
| 容器子节点的 `parentId` | `isInLoop` / `loop_id`、`isInIteration` / `iteration_id`、子节点 `zIndex` |
| loop / iteration 节点本身的配置 | 起始节点 `<id>start`、它到入口节点的连线、容器尺寸 |

完整的最小示例见
[handwritten_minimal_loop.yml](../tests/fixtures/workflow/handwritten_minimal_loop.yml)：
文件中没有坐标、`zIndex`、`loop_id` 和起始节点，执行 `layout` 后即可通过校验。

## 现状验证

### 真实 Dify 页面与运行（Dify 1.13.3，2026-12-18）

在本地启动独立的 Dify，导入工作流后在浏览器画布上逐条检查连线和节点：

| 用例 | 结果 |
|------|------|
| issue 2 的原始文件 | 重现问题：6 条连线被循环框遮挡 |
| 同一文件执行 `layout` 后 | 没有遮挡、重叠或越界 |
| CLI 生成的 5 个工作流（循环、迭代、循环内分支、chatflow、并行容器） | 同上 |
| 手写最小示例执行 `layout` 后 | 同上 |
| 36 个节点的压力用例，5 种布局 | 同上 |

另将 CLI 生成的 5 个工作流和手写示例中的 LLM 节点换成代码节点后实际运行，6 个全部成功，
循环变量累加、跳出条件、条件分支和迭代输出均符合预期。**LLM 和第三方工具节点尚未实际运行。**

压力用例还暴露出节点高度问题：Dify 的节点会随条目和描述变高，而布局原先一律按 90px 计算，导致重叠。
现在由 `dify_workflow/node_sizes.py` 按实测值估算；Dify 调整节点样式后需要重新测量。

### 本地检查

- 最小示例在 `tree`、`linear`、`hierarchical`、`vertical`、`compact` 五种布局下均结构正确、节点不重叠；`tree` 布局的结果通过 `validate` 和 `checklist`。
- 在该示例中故意写错，执行 `layout` 后再 `validate`：

| 手写时的典型错误 | 结果 |
|------------------|------|
| 只写 `loop_id`，漏写 `parentId` | 能发现（提示节点不可达，原因不够直接） |
| 提示词引用不存在的节点 | 能发现 |
| 提示词引用不存在的变量 | 能发现 |
| 节点类型写错 | 能发现（文件无法解析） |
| 图中存在环 | 能发现 |
| 循环内的节点直接连到循环外 | 能发现 |
| `assigner` 的 `operation` 写错 | 能发现 |
| 容器没有与上游连接 | 能发现 |
| `if-else` 的 `sourceHandle` 不对应任何分支 | **漏检** |
| 工具节点 `tool_parameters` 引用不存在的变量 | **漏检** |

## 待办

### Skill

- [ ] `SKILL.md` 的主流程改为"直接写 YAML → `layout` → `validate` / `checklist` → 修改"，`edit` 命令降为可选的小改动手段
- [ ] 增加 DSL 编写规则：顶层结构、最小可用示例、变量引用、分支 `sourceHandle`、容器与 `parentId`
- [ ] 每种节点提供可直接复制的 YAML 片段，并补齐缺少说明的节点
- [ ] 调整 `node-types.md` 中"用 CLI 而不是手写 YAML"构建容器的说法
- [ ] `skills/` 与 `.github/skills/` 保持同步

### 兜底工具

- [ ] 校验 `sourceHandle` 是否对应 `if-else`、`question-classifier`、`human-input` 的真实分支
- [ ] 校验 `tool_parameters` 中的变量引用
- [ ] 只写 `loop_id` / `iteration_id` 而漏写 `parentId` 时自动补全，或给出直接的提示
- [ ] 修复 `tool_configurations` 误报：Dify 自带示例 `search_dify_from_2023_to_2025.yml` 目前被误判为不合法
- [ ] 评估提供一个合并命令，一次完成补全、排版和校验

### CLI 收敛

- [ ] 保留：`layout`、`validate`、`checklist`、`inspect`、`diff`、`export`
- [ ] 评估 `edit`、`config` 的去留；在确认没有用户依赖之前只降低推荐级别，不删除

### 测试

- [ ] 让模型只依据 skill 编写多种工作流，统计首次通过率和修改轮数
- [ ] 覆盖 workflow、chatflow、分支、循环、迭代和工具节点
- [x] 将含循环、迭代、分支的工作流导入真实的 Dify，确认画布显示与运行结果
- [ ] 配置模型和工具后，实际运行 LLM 节点和工具节点
- [ ] 将上述页面检查做成可重复执行的脚本

## 完成标准

1. 模型仅依靠 skill 就能写出上述各类工作流，不需要调用 `edit` 命令。
2. 上表中的典型错误全部能被自动修复，或得到指明位置和改法的报错。
3. 通过校验的文件可以导入 Dify，连线可见、节点不重叠，并能正常运行。
