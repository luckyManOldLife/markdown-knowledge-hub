# 最终方案

## 结论

Markdown Knowledge Hub 不直接二次封装 SiYuan、Wiki.js、SilverBullet 或
Quartz，而是吸收它们最有价值的部分，形成一个数据层唯一、入口可替换的个人知识系统：

- Markdown Vault 是持久数据；
- Obsidian 是首选桌面和移动编辑器；
- Self-hosted LiveSync 是首选多设备同步；
- 自研 Web 是私有 Wiki、浏览器编辑器和 AI 入口；
- 搜索、向量、摘要和对话都是可重建派生数据；
- Git 与 Restic 用于版本和备份，不参与核心读写。

## 为什么这是最终选择

### 不以 SiYuan 为核心

SiYuan 的块模型和中文体验优秀，但原生内容格式不是 Markdown。它适合将块数据作为
主数据的用户，不符合本项目的数据可迁移目标。

### 不以 Wiki.js 或 Docmost 为核心

两者适合团队协作、权限和数据库驱动的文档管理，但页面运行状态以数据库为核心。
Markdown 可以导出，却不是最简单的直接数据形态。

### 不直接使用 SilverBullet

SilverBullet 是优秀的原生 Markdown Web Wiki，但同时使用 SilverBullet 与 Obsidian
会出现两个编辑语义和扩展系统。项目采用自研的最小 Web 编辑层，统一并发控制和后续
AI 引用模型。

### 不把 Quartz 或 MkDocs 作为主界面

静态 Wiki 生成器适合发布，但浏览器编辑、实时权限、AI 流式回答和增量状态需要额外
应用。项目用 Next.js 实现同一套 Wiki 界面，未来仍可提供 Quartz/MkDocs 导出适配器。

## 最终架构

~~~text
Obsidian desktop/mobile
          |
   Self-hosted LiveSync
          |
       CouchDB
          |
    livesync-cli
          |
    Markdown Vault <-------- Browser editor
          |
          +-------- Wiki rendering
          |
          +-------- file watcher
                       |
               parser and chunker
                       |
         lexical + dense hybrid index
                       |
             reranker and cited AI
~~~

## 技术栈

| 层 | 选择 | 原因 |
|---|---|---|
| 内容 | UTF-8 Markdown + YAML | 可迁移、可检查、编辑器无关 |
| 桌面与移动编辑 | Obsidian | 编辑体验和插件生态成熟 |
| 同步 | Self-hosted LiveSync + CouchDB | 移动端优于 Git，开源可自托管 |
| 服务器镜像 | livesync-cli | 将同步状态双向映射为真实文件 |
| Wiki/Web | Next.js 16 + React 19 | Wiki、编辑和 AI 使用同一界面 |
| 文件 API | FastAPI | Python 文档与 AI 生态成熟 |
| 并发控制 | SHA-256 ETag | 防止多入口静默覆盖 |
| 全文与向量 | PostgreSQL + pgvector | 复用现有数据库，支持全文、向量和可重建索引 |
| 中文嵌入 | 百炼 qwen3.7-text-embedding，1024 维 | 云端效果优先，不占用服务器 CPU 和内存 |
| 重排 | 百炼 qwen3-rerank | 对中文候选结果做精排 |
| 生成模型 | OpenAI-compatible gpt-5.6-sol | 通过现有网关接入，模型可替换 |
| 文档解析 | Docling + MarkItDown | PDF、Office、HTML 转 Markdown |
| 备份 | Restic + 可选 Git | 加密增量备份与可读版本历史 |
| 监控 | Prometheus + Loki + Grafana | 复用目标服务器现有设施 |

## 目标服务器部署

当前服务器 4 核、8GB 内存、无 GPU。推荐部署方式：

- Web 和 API 约占 300 至 700MB；
- CouchDB 与 LiveSync 镜像约占 200 至 600MB；
- PostgreSQL 与 pgvector 承载可重建的检索索引；
- Embedding、Rerank 和生成模型均使用云端 API；
- 生成式模型默认使用可替换的 OpenAI-compatible API；
- 不在该服务器长期常驻大型本地 LLM。

域名建议：

- kb.xiaor115.cc：Wiki、编辑和 AI；
- sync.xiaor115.cc：LiveSync HTTPS 入口；
- API、CouchDB 和索引服务不直接暴露公网。

现有 Nginx ops-auth 保护 kb.xiaor115.cc。LiveSync 入口使用 CouchDB 账户、
严格 CORS、速率限制和 TLS，不经过面向浏览器页面的登录跳转。

## 数据规则

1. 核心笔记必须是 Markdown。
2. 附件是普通文件；大型原始材料可以存入 MinIO。
3. 数据库不能保存唯一一份知识内容。
4. AI 回答必须引用文件路径和标题区块。
5. AI 修改必须形成可审查的 Markdown 差异。
6. 同步不是备份；Vault 必须有独立快照。
7. 私有目录可以明确排除在搜索和 AI 索引之外。

## 实施顺序

### 已完成

- 开源项目和 MIT 许可证；
- Markdown 文件 API；
- 路径穿越和隐藏目录防护；
- 原子写入和 ETag 冲突检测；
- Wiki 列表和阅读页；
- 浏览器 Markdown 编辑；
- Docker Compose；
- API、前端构建和真实浏览器验证。
- Self-hosted LiveSync、CouchDB 与 livesync-cli 同步链路；
- PostgreSQL、pgvector 及必要扩展；
- qwen3.7-text-embedding、qwen3-rerank 和 gpt-5.6-sol 三模型连通性。
- 支持 source map 的 Markdown parser、标题感知切片和版本化内容哈希；
- PostgreSQL trigram/pgvector 混合索引与增量对账 indexer；
- Top 40 召回、RRF、Top 10 重排及明确降级状态；
- 服务端校验引用的知识问答 API 和响应式 Web Ask 页面；
- 20 条中文合成评测集、阈值门禁和脱敏结构化日志。

### 下一阶段

1. 完成生产 RAG 评测、部署和浏览器验收；
2. 身份传递、细粒度授权和审计边界；
3. 附件上传、网页剪藏、PDF/Office ingestion；
4. notebook/folder scope 与 MCP 工具；
5. Restic 加密离站备份和恢复演练。
