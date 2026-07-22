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
| 全文与向量 | LanceDB | 嵌入式、轻量、索引可重建 |
| 中文嵌入 | Qwen3-Embedding-0.6B | Apache-2.0、多语言、CPU 可运行 |
| 重排 | Qwen3-Reranker-0.6B | 提升中文检索精度，按需加载 |
| 文档解析 | Docling + MarkItDown | PDF、Office、HTML 转 Markdown |
| 备份 | Restic + 可选 Git | 加密增量备份与可读版本历史 |
| 监控 | Prometheus + Loki + Grafana | 复用目标服务器现有设施 |

## 目标服务器部署

当前服务器 4 核、8GB 内存、无 GPU。推荐部署方式：

- Web 和 API 约占 300 至 700MB；
- CouchDB 与 LiveSync 镜像约占 200 至 600MB；
- 索引服务和本地量化嵌入约占 1 至 2GB；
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

### 下一阶段

1. Obsidian Wiki links、反向链接、标签和目录树；
2. Self-hosted LiveSync 与 livesync-cli 容器；
3. 文件监听、Markdown AST 和增量索引；
4. 中文混合检索与引用；
5. AI 问答、MCP 和网页剪藏；
6. Restic 离站备份与现有监控集成。
