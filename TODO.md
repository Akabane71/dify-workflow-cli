[x] 追加mermaid图输出给AI看,dify-workflow inspect chat.yaml --mermaid （DSL->mermaid）

[x] 目前阶段的 DSL图太抽象了，AI不好看哪几个节点连接上，需要追加一个更可视化的方法

[x] 废弃一些CLI命令
* 扫描 dify-test 源码 `dify-workflow scan` (已废弃，加了 deprecation warning)



[x] 一键优化布局的按钮，一条线型布局的工作流太难使用了

[] 优化默认的 tree 功能，我要他展示是一个类似unix 系统的 tree，最大深度为 10，超过允许使用类似 tree -把他当成文件系统一样访问

[] 路线图：跟进 Dify 新版本、插件与全量操作、模型直接写 YAML、逻辑正确性校验，见 [路线图](docs/roadmap.md)

[] 下一阶段：模型通过 skills 直接写 DSL，CLI 只保留兜底和排版，见 [规划](docs/next-stage-skill-first.md)
