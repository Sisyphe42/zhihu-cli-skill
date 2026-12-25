---
name: zhihu
display_name: 知乎
display_name_en: Zhihu
description: >-
  使用知乎开放平台搜索知乎和全网内容、检索与上传知识库，通过「全网事实 × 知乎实测 × 知识库约束」完成深度研究、知乎观察与近况速览（输出全面 Markdown 报告与精排单文件 HTML 网页）；获取热榜、调用知乎直答、发现适合回答的问题、查看问题下的回答摘要，读取本人创作全文、评论、账号与单篇创作数据，以及关注与收藏，查询开放 API 剩余额度，或协助知乎黑客松参赛与作品开发，以及查看、创建和发布 AI Works 项目。用户提到知乎搜索、全网搜索、深度研究、方案选型对比、消费避坑对账、知乎观察、热点专题策展、观点交锋、近况速览、近期动态、社区观点、真实经验、热点、热榜、知乎直答、问题推荐、选题、回答摘要、我的知乎内容、我的关注、我的收藏、知识库、RAG、API 额度、剩余额度、用量、知乎黑客松、AI Works、作品发布、知乎登录接入、开放平台、API、MCP、Access Secret，或要求查看、安装和配置知乎 Skill 时使用。深度研究优先返回搜索原始来源；本人数据和知识库只读取完成任务所需的最小范围。
description_zh: >-
  结合全网事实、知乎高赞实测与知识库完成深度研究、知乎观察与近况速览（交付全面 Markdown 与精排 HTML），
  搜索知乎与全网内容，获取热榜和直答，发现选题，读取本人创作数据、关注和收藏，
  管理知识库、查询 API 额度，获取知乎黑客松参赛与开发指引，并查看、创建和发布知乎 AI Works 项目。
description_en: >-
  Combine web facts, Zhihu community insights, and knowledge bases for deep research,
  topic curation, and recent briefs (delivering Markdown reports and standalone HTML pages),
  search Zhihu and the web, explore trends and AI answers, discover topics,
  access your content data, follows and favorites, manage knowledge bases,
  check API quotas, get Zhihu hackathon guidance, and view, create, and publish Zhihu AI Works projects.
category: writing
version: 0.8.1
author: 知乎
---

# 知乎开放平台

当前 Skill 版本：0.8.1

通过知乎官方 CLI 使用公共知识与当前用户自己的知乎 Context。日常任务优先调用 CLI；AI Works按下方入口读取业务流程及HTTP调用说明；开发接入场景按需读取HTTP API、OAuth或MCP文档。

## 按任务选择入口

- 了解黑客松赛程、报名、组队或提交要求：直接读取 [参赛与项目流程](references/hackathon.md)。
- 开发知乎登录或授权用户数据接入：黑客松作品读取 [黑客松 OAuth 接入](references/hackathon-oauth.md)，其他应用读取 [OAuth 应用集成](references/oauth.md)。
- 完成深度研究（方案选型对比、消费避坑对账、机制深挖）、知乎观察（热点/争议话题多维观点策展）或近况速览（产品/技术/领域近期新动作与内行风向），或生成研究报告与专题网页：进入下方检查与初始化流程，随后按 [研究场景](#研究场景) 路由到对应的 `references/zhihu-research-*.md`。
- 通过 CLI 调用搜索、热榜、直答、问题、本人数据、知识库或额度能力，以及安装、配置 CLI：进入下方检查与初始化流程。

前两类任务不以 CLI 安装或 Access Secret 配置为前置条件；需要调用开放平台业务接口时，再按对应文档配置凭证。任务同时需要 CLI 能力时，只为该部分执行 CLI 检查。

## AI Works

查看、创建、修改、部署或发布AI Works项目时，先完成下方CLI检查和认证，再按任务读取资料：

- 任务范围、项目资料、用户确认及业务步骤：[AI Works业务指引](references/ai-works.md)。
- 实际请求、字段或响应判定：[AI Works HTTP调用与接口](references/ai-works-http.md)，执行`http request`。
- 需要工程检查、打包或上传新素材时：[AI Works依赖准备](references/ai-works-dependencies.md)。只读项目与纯文字修改按业务指引加载必要资料。

业务指引按AI Works交付内容维护。项目操作使用CLI自动鉴权；工程准备和素材上传按对应外部依赖执行。

## CLI 首次检查与初始化

每个 Session 第一次需要使用 CLI 时，先定位本文件所在的 Skill 根目录，再运行一次无副作用的状态检查。同一 Session 后续调用不要重复检查，也不要先调用 PATH 中来源不明的 `zhihu-cli`。

Skill 的安装、升级、备份与回滚由宿主管理。若宿主创建备份，应备份完整的 Skill 目录，并存放在非自动发现区域；不得在任何 Skill 自动发现目录中创建同名、带后缀或其他仍可被识别为 Skill 的备份目录，避免宿主同时发现多个 `zhihu` Skill。

```bash
# macOS / Linux
bash <skill-dir>/scripts/run.sh status

# Windows PowerShell
powershell -ExecutionPolicy Bypass -File <skill-dir>/scripts/run.ps1 status
```

根据返回 JSON 处理：

1. `installed=false` 或 `cli.compatible=false`：说明安装或升级所需变更，沿用用户已有授权；缺少授权时再询问，兼容前不调用业务命令。安装到用户目录，不需要管理员权限、不修改 PATH。
2. `update_check.status=unavailable` 只表示不能确认远端版本；本地已安装且兼容时可以继续任务，不能据此绕过最低版本门禁或声称最新版。可选更新在当前任务完成后提醒，安装/升级仍需对应授权。
3. 已授权安装或升级时运行对应平台的 `scripts/setup.sh` 或 `scripts/setup.ps1`，保存返回的绝对 `binary_path`，再次运行 status 确认安装与兼容。失败停止，不把加载 Skill 当作自动升级。
4. `auth.configured` 只表示有无配置，不证明凭据有效。`false` 或业务明确返回 `AUTH_REQUIRED` 时，按当前任务/用户授权进入下方网页登录；业务 `AUTH_INVALID`（或 `Code=20001`）先说明现有凭据失效，再引导登录。已有配置则直接执行任务，不先机械验证；网络、限流、策略和未知错误不触发新登录。若 `AUTH_INVALID` 来自 login 领取后对新凭据的验证，本轮停止，不再次启动登录。
5. 用户明确要求“安装并初始化”或提供完整初始化安装 prompt，已包含安装、登录验证及一次最小业务验收授权，无需逐项重复询问；只授权安装则不主动发起登录和业务验收。

### 网页登录与接续

用 status/setup 返回的 `binary_path`，启动**一个能持续运行并及时读取 stderr 的进程**：

```text
<binary_path> login
```

- **启动前安排宿主运行预算。** `login` 会持续轮询、等待用户在网页确认，默认总等待最多10分钟；宿主工具的硬执行时限须覆盖CLI的等待预算及收尾。CLI的 `--timeout` 不能延长外层工具时限，不要为了适配普通短命令的时限而擅自缩短登录等待。选择能保留运行进程、分阶段读取输出的宿主能力；若做不到，先说明限制，请用户在可信本地终端运行同一个CLI路径，不启动无法完成交接的授权。
- **展示链接后续等同一进程。** 立即读取stderr，把CLI实际返回的网址和用户码展示给用户，说明需在网页核对账号并批准。保存工具返回的进程标识或会话句柄，继续通过该句柄等待并读取输出；不要等CLI退出才展示链接，也不要重复启动login。工具报告仍在运行、单次等待窗口结束或暂时没有新输出，都不等于CLI退出或登录失败；当前CLI在轮询期间可能没有新输出。无需嗅探SSH/GUI，浏览器可在另一设备使用，不假装已经打开网页。
- **按真实结束条件收尾。** 用户明确取消时终止对应子进程并确认退出；CLI实际退出或返回登录超时时按结果处理。不能仅因链接已展示、用户去网页操作或暂时无输出就主动终止进程。宿主超时或无法继续托管时，核对进程是否仍在运行并如实说明，不能把工具等待返回当作取消，也不让进程失去跟踪。网页批准后仍需原CLI继续领取，后端才会创建Key；若进程已结束，不继续引导用户批准旧链接，不声称会自动创建或保存Key，也不自动重开授权。
- 只有进程退出码为 `0`，且 stdout 是合法的 `ok=true`、`status=READY`、`credential.verification=valid`，`credential.source` 为 `environment` 或 `keychain` 的 JSON，才认定已就绪。已有有效凭据也可返回 READY，不代表一定创建了新 Key；网页批准、pending 或已签发均不能代替本机 READY。
- 成功后继续原先已经授权的任务；结果未知的写操作先核对结果，不直接重放。login 已通过不消耗内容额度的凭据验证；新凭据验证遇暂态故障仍托管原进程，不重新登录。成功后不再机械调用 `auth status --verify` 或 `me contents`。仅在用户明确要求初始化验收时，再执行一次 `me contents --type all --limit 1`；会调用接口并可能消耗额度，空列表也算成功。
- 只有用户主动要求换新 Key 时才用 `login --reauthorize`。环境变量阻止新授权时通过宿主配置处理，不擅自清除。`KEYCHAIN_UNAVAILABLE` 时停止，不反复登录；无浏览器不等于无凭据库。没有可用系统凭据库时，说明宿主 Secret Store/进程环境变量或用户明确选择的[手工配置](references/cli.md#手工配置)入口，不承诺所有场景无需 Secret。
- `next_action=request_access_secret` 保留机器兼容含义，按上述分支进入登录引导；它不是要求用户把 Secret 发到聊天。用户已明确选择手工配置并提供凭据时，使用 `auth set --secret-stdin`，不把凭据拼进命令参数、复述或落盘。

本次任务的所有 CLI 调用都使用状态检查或 setup 返回的 `binary_path`。下文 `<CLI>` 均代表这个绝对路径，不是要求 PATH 中存在裸命令。

Skill 包不携带 CLI 二进制。setup 获得用户授权后，从发布时注入的官方 HTTPS manifest 只下载当前平台版本，校验 host、文件大小、SHA-256、归档结构和二进制自报版本后安装到用户目录；不使用 sudo，也不修改 PATH。Linux 默认遵循 XDG 用户数据目录；桌面凭据使用 Secret Service，headless 使用进程级 `ZHIHU_ACCESS_SECRET`。安装协议和故障处理见 [CLI 使用文档](references/cli.md)。

## 选择能力

| 用户目标 | 命令 | 边界 |
|---|---|---|
| 找知乎回答、文章、经验或观点 | `search zhihu` | 返回知乎社区原始内容和链接，适合阅读、研究和保留证据 |
| 找新闻、官网或外部权威来源 | `search global` | 返回知乎之外的全网来源 |
| 同时需要社区观点和外部证据 | 两种搜索分别调用 | 分开检索后综合，不把两类来源混成一个黑盒 |
| 了解当前关注热点 | `hot` | 只代表当前热度；需要解释或核实时继续搜索 |
| 快速获得综合答案 | `answer` | 先检索再生成答案，不替代原始资料研究 |
| 根据本人画像发现待回答问题 | `question recommend` | 使用当前 Access Secret 所属账号画像，返回问题标题和链接 |
| 根据主题发现待回答问题 | `question recommend --query` | 用用户给出的主题或关键词推荐问题 |
| 查看问题下的回答摘要 | `question answers` | 返回服务提供的 Summary 和回答链接，不生成 AI 摘要或返回全文 |
| 查看本人全文、评论和创作数据 | `me content/comments/stats/content-stats` | 只读当前账号，先阅读 [创作能力](references/creator.md) |
| 查看我的创作、关注和收藏 | `me ...` | 只查询当前 Access Secret 所属账号的公开范围数据 |
| 查看或检索知识库 | `knowledge bases/items/search` | 只读取完成任务所需的知识库和分页结果 |
| 上传文件到知识库 | `knowledge upload` | 只上传用户明确指定的单个文件，固定使用 `--progress` |
| 查看已发布的 AI Works 项目，管理草稿、预览和发布自己的项目 | [AI Works](#ai-works) 使用 `http request` | 支持源码和站外链接，正式发布前须取得用户确认 |
| 查看开放 API 额度 | `quota` | 查询当前账号的当日统一额度；只在用户需要余额或调用判断时查询 |

只调用完成用户目标所需的最小组合。深度研究、事实核查、观点比较和原文阅读使用搜索，不用直答替代原始资料。

### 研究场景

| 场景 | 何时使用 | 指南 |
| --- | --- | --- |
| **深度研究**<br>`deep-research` | 「怎么选、值不值、为什么、在什么条件下成立？」（技术选型、消费决策、方案评估、机制深挖） | [深度研究指南](references/zhihu-research-deep.md) |
| **知乎观察**<br>`observer` | 「这个话题现在情况如何？内行怎么看？各方在争什么？」（公共事件、行业争议、文化作品、热点专题） | [知乎观察指南](references/zhihu-research-observer.md) |
| **近况速览**<br>`recent-brief` | 「这个产品/技术/领域最近有什么新动作？内行风向怎么变了？」（近期动态补课、版本跟进、趋势扫描） | [近况速览指南](references/zhihu-research-recent.md) |

## 调用

不确定参数、输出或边界时，先运行 `<CLI> <command> --help`。CLI help 是当前版本的运行时事实源；`<CLI> capabilities` 提供机器可解析的能力清单。

### 搜索知乎

```text
<CLI> search zhihu --query "用户问题" --count 10
```

优先使用返回的 `Title`、`AuthorName`、`ContentText` 和 `Url`。搜索摘要不是完整原文。

### 搜索全网

```text
<CLI> search global --query "用户问题" --count 10
```

需要站点、时间、索引库等高级筛选时，先运行 `<CLI> search global --help`。

### 获取知乎热榜

```text
<CLI> hot --limit 20
```

热榜适合发现议题，不等于事实核查或完整事件解释。

### 调用知乎直答

```text
<CLI> answer --query "用户问题"
```

需要切换快速、深度思考或智能检索模型，以及使用流式输出时，先运行 `<CLI> answer --help`。

### 发现问题与查看回答摘要

```text
<CLI> question recommend --count 5
<CLI> question recommend --query "用户指定的主题" --count 5
<CLI> question answers --question-url "https://www.zhihu.com/question/123" --limit 20
```

- 使用 `question recommend` 推荐问题：用户未指定主题时省略 `--query`，明确给出主题时传入 `--query`。不能传空值或纯空白，也不自行编造主题。
- `answers` 返回服务提供的 `Summary`，不把它描述成 AI 摘要，也不当作回答全文。
- 单页可能不足 `Limit` 或为空；以 `Paging.IsEnd` 判断结束。用户需要更多回答时，将 `NextOffset` 传给 `--offset`，不按条数计算偏移。若 `IsEnd=false` 但缺少 `NextOffset`，停止自动翻页并报告分页信息不完整。

### 查看我的创作和关注

```text
<CLI> me contents --type all --sort ts --order desc --offset 0 --limit 20
<CLI> me followees --offset 0 --limit 20
```

`me contents` 列表只返回标题与摘要，不把 `Summary` 当作完整正文。分页响应的 `Paging.IsEnd=false` 时，只有用户需要更多结果才使用 `NextOffset` 请求下一页。

### 查看本人全文、评论和创作数据

先阅读 [创作能力](references/creator.md)，按用户目标选取单一能力。全文与评论分别调用，不默认联查。

```text
<CLI> me content --content-url "https://zhuanlan.zhihu.com/p/123"
<CLI> me comments --content-url "https://www.zhihu.com/answer/123" --limit 20
<CLI> me stats --type all
<CLI> me content-stats --content-url "https://zhuanlan.zhihu.com/p/123"
```

### 查看我的收藏

```text
<CLI> me favorites recent --limit 20
<CLI> me favorites lists --limit 20
<CLI> me favorites items --url-token 123456789 --offset 0 --limit 20
```

- `recent` 只表示近期收藏，没有分页，不等于完整历史。
- 读取指定收藏夹时，先从 `favorites lists` 获取 URL Token，再调用 `favorites items`。
- 收藏夹列表当前没有 Paging，服务端忽略 Offset；CLI 因此只提供 `--limit`，不承诺遍历全部收藏夹。

本人命令不得添加 OAuth Token、用户 ID 或其他代查参数。未经用户明确要求，不把完整关注或收藏写入文件或长期记忆。

### 使用知识库

```text
<CLI> knowledge bases --scope all
<CLI> knowledge items --base-id 7526139256098382426 --limit 20
<CLI> knowledge search --query "用户问题" --scope personal --limit 10
<CLI> knowledge upload --file "/absolute/path/to/file.pdf" --progress
```

- `items` 的 Cursor 是服务端返回的不透明值；只有 `HasMore=true` 且用户确实需要更多结果时才继续。
- `search` 至少重复传入一个 `--base-id` 或 `--scope`，不要使用逗号拼接多个值。
- 遇到空结果或限流时不要循环调用。
- 只有用户明确指定文件并授权上传时才调用 `upload`；不扫描目录、不批量上传，固定携带 `--progress`。
- 上传默认客户端等待上限为 200s；慢网络可显式调高 `--timeout`。超时或断线后先用 `knowledge items` 核对，不能无条件重传。

### 查询额度

```text
<CLI> quota
<CLI> quota --api-id knowledge
<CLI> quota --api-id knowledge --api-id tools
```

- 用户询问“还剩多少额度”时调用 `quota`；不定时轮询，也不为每次普通请求预先查询。
- 默认返回全网搜索、知乎搜索、热榜、问题发现、知乎用户数据、创作能力、直答、知识库和小工具 9 个统一额度项；展示名称与 Console 文档一级标题一致。
- 用户只关心部分能力时重复传入`--api-id`；合法值依次为`global_search`、`zhihu_search`、`hot_list`、`question_discovery`、`zhida_openai`、`tools`、`knowledge`、`user_data`、`creator`。
- 问题推荐和回答摘要共用 `question_discovery` 问题发现额度；本人全文、评论、账号统计、单篇统计共用 `creator` 创作能力额度。实际额度以 `quota` 查询结果为准，不根据固定默认次数推断。
- 知识库和小工具分别使用 `knowledge`、`tools` 统一额度。
- 用 `TotalQuota`、`TotalUsed`、`RemainingQuota` 回答当前自然日状态；查询本身不消耗这些业务额度。
- 用户也可打开[个人中心](https://developer.zhihu.com/profile)的「用量统计」查看额度和使用情况。

## 知乎黑客松

按当前任务读取对应资料，无需一次加载全部文档：

- 报名、组队、建项、赛程及交付材料：[参赛与项目流程](references/hackathon.md)。报名、邀请队员和提交作品等外部操作按用户明确请求执行。
- 赛事应用凭证、知乎登录、会话及用户数据接入：[黑客松 OAuth 接入](references/hackathon-oauth.md)；基础信息的字段与错误处理见 [授权用户基础信息 API](references/hackathon-user-profile-api.md)。

OAuth 用户的创作列表提供标题与摘要。本人全文、评论和统计仍遵循 [创作能力](references/creator.md) 的本人身份限制。

## 呈现搜索结果

根据用户问题组织结论，并把支撑判断的来源放在附近：

```text
结论或资料说明

- 标题 — 作者
  最相关的原始摘要
  原文链接
```

优先保留真正支撑回答的结果，不机械罗列全部返回项。来源冲突时直接呈现差异，不强行合并。

## 按需读取参考资料

- 深度研究（方案选型对比、消费避坑对账、定制可视化图解与 `visuals.json`）：读取 [深度研究指南](references/zhihu-research-deep.md)，配合 `scripts/zhihu-research-render.py` 渲染单文件 HTML。
- 知乎观察（热点事件、行业争议、文化作品多维观点策展与 `page.json`）：读取 [知乎观察指南](references/zhihu-research-observer.md)，配合 `scripts/zhihu-research-render.py` 渲染单文件 HTML。
- 近况速览（产品/技术/领域近期新动作与知乎内行风向及 `page.json`）：读取 [近况速览指南](references/zhihu-research-recent.md)，配合 `scripts/zhihu-research-render.py` 渲染单文件 HTML。
- 安装、认证、完整命令、输出和错误：读取 [CLI 使用文档](references/cli.md)。
- Access Secret 申请、额度、术语和联系方式：读取 [开放平台指南](references/open-platform.md)。
- 在代码或服务中直接接入公共内容 API：读取 [HTTP API 文档](references/http-api.md)。
- 知识库命令、上传进度和 HTTP 字段：读取 [CLI 使用文档](references/cli.md) 和 [HTTP API 文档](references/http-api.md) 的知识库章节。
- 额度命令、额度项标识和 HTTP 字段：读取 [CLI 使用文档](references/cli.md) 和 [HTTP API 文档](references/http-api.md) 的额度章节。
- 问题发现、回答摘要及分页：读取 [CLI 使用文档](references/cli.md) 和 [HTTP API 文档](references/http-api.md) 的问题章节。
- 开发本人或 OAuth 授权用户的创作列表、关注和收藏能力：读取 [用户数据 API](references/user-api.md)；本人全文、评论和统计读取 [创作能力](references/creator.md)。
- 黑客松以外的应用开发“知乎登录”或代表其他已授权用户访问数据：读取 [OAuth 应用集成](references/oauth.md)，需要创作列表、关注或收藏时再读取 [用户数据 API](references/user-api.md)。CLI 日常调用不使用 OAuth。
- 在 MCP 客户端中配置知乎现有服务：读取 [MCP 接入文档](references/mcp.md)。本 Skill 不建设新的 MCP Server。

日常调用不要自行重写 CLI 已封装的 HTTP 鉴权、时间戳、重试和错误处理。根据对应命令返回的 `Code`、`Message`、`Data` 或 Chat Completions 字段处理结果。

## 错误处理

- `AUTH_REQUIRED`：按上方网页登录流程处理；`AUTH_INVALID` 或业务 `Code=20001`：先说明当前凭据失效，再按已有授权登录，不回显原值。
- `ENV_SHADOWS_KEYCHAIN`：说明CLI优先使用`ZHIHU_ACCESS_SECRET`。用户若要改用系统凭据库中的Key，应从终端或Agent宿主实际注入配置中移除该变量，并重新启动对应终端或进程；不擅自清除，不反复登录。
- `KEYCHAIN_UNAVAILABLE`：停止登录并说明本地状态；若提示恢复失败，先检查凭据库。无可用凭据库时使用宿主 Secret Store，不反复尝试 login。
- `LOGIN_CANCELLED` / `LOGIN_TIMEOUT` / `AUTHORIZATION_DENIED` / `AUTHORIZATION_EXPIRED`：本次结束；只有用户主动要求才重开。
- `AUTHORIZATION_CREATE_UNKNOWN` / `CREDENTIAL_ALREADY_ISSUED` / `AUTH_PROTOCOL_ERROR`：停止，不自动新建或重领；如已有Key可能遗留，提示按需在个人中心管理，不自动删除。
- `KEY_LIMIT_REACHED`：展示返回的 `action_url`，由用户管理Key后主动重新登录；未满额的保存失败不把手工删除设为重开必经步骤。
- 配额或频率限制：停止额外发起的重复调用，说明受影响能力和服务端错误；`login`领取阶段的暂态等待由CLI内部处理，仍运行时继续托管，不据此终止或另启登录进程。
- 搜索无结果：缩短或改写查询；不要把鉴权失败误报为无结果。
- 服务端错误或超时：遵循 CLI 返回，不额外重试直答 POST。
- 知识库上传超时或断线：结果可能未知，先列出目标知识库内容确认，不直接重传。
