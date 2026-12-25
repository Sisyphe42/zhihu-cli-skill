# 依赖准备

## 何时加载

| 当前步骤 | 需要的依赖 |
| --- | --- |
| 按链接／ID查看已发布详情 | 不需要 helper 或 uploader |
| 查本人项目、续编或保存文字资料、外链提交、只查发布进度 | 不需要 helper 或 uploader；有新图片上传时例外 |
| 从零准备可部署工程、修改源码后重新检查打包 | helper |
| 上传封面、正文图片 | uploader 的 upload_image，须支持 aiworks |
| 上传最终源码 ZIP | uploader 的 upload_object，须支持 calculate_md5 |
| 已有有效源码仅修改资料、声明或测试凭据 | 复用原源码，不强制运行 helper 或重新上传 |

按本次目标提前检查所需工具。需要准备并上传新的源码包时，在创作和打包前确认 helper 与 uploader 可用。需要上传图片时检查图片上传工具。优先使用已安装、已连接的工具。只为本次已授权的步骤准备依赖。只保存文字草稿时跳过上传准备。源码上传前还需执行资格检查。

提前检查可尽早发现缺少的工具。工具未就绪时，继续完成已授权且不依赖该工具的准备工作。需要用户重开会话或重启时，说明操作及恢复位置。工具就绪后再继续上传等相关步骤。

项目请求由 CLI 使用已配置的 Access Secret 自动鉴权；上传依赖按自身认证指引接入同一份凭据。不为了调用项目接口而安装 uploader，也不在本 Skill 中另建凭据存储流程。

先从当前宿主已加载 Skill、安装目录或安装记录定位实际依赖；已有 MCP 配置可用于核对运行目录，但不能仅凭目录可读或配置存在就宣称 Skill 已安装、工具已就绪。普通源码或开发仓库不自动作为安装来源；若现有配置指向这类目录，先说明来源，用户已明确指定复用时沿用，否则按动态来源安装，并在变更已有 MCP 指向前确认目标。不要因当前会话没有工具就反复安装。

复用同一个已确认目录，不在用户工程里遍历密钥、另装同名副本或重复注册 MCP。无法判断安装作用域或有多份同名安装时先确认目标，安装只面向当前宿主及已确定作用域。

## uploader

### 发现与能力

先定位实际目录，只读 SKILL.md frontmatter 的名称和 metadata.version。最低要求为 **0.2.0rc2**，满足该门槛的候选版和正式版均可使用，仍须核对实际工具能力；低于该版本的安装不能用于本 Skill。

版本按 MAJOR、MINOR、PATCH 三段数字比较；三段相同时，正式版高于 rc 版，rc 序号按数字比较。例如 `0.2.0rc1 < 0.2.0rc2 < 0.2.0rc10 < 0.2.0`，不能按字符串排序或忽略 rc。

低于最低兼容版本时，直接按下节的 uploader 版本接口及“旧版迁移”指引升级。升级前跳过旧版认证、更新检查及 MCP 初始化。升级后读取新版 authentication.md、mcp-setup.md、update.md，再按需处理认证和 MCP 初始化。版本无法确认时，先核对安装是否完整。

已满足最低版本时再读取该安装的新版指引，用同目录的 `--version` 核对磁盘版本。确认当前 MCP 使用已验证的启动命令与目录。安装或配置变化后，按宿主支持的方式重新连接，再核对所需工具及参数。有 `serverInfo.version` 时用作辅助证据，缺少时以实际启动配置、重连结果和工具能力核验。版本或目录不一致时按初始化指引修复加载路径并重新核对。

需要图片时检查当前 upload_image 的 scene_name 枚举含 aiworks；需要源码时检查 upload_object 具有 scene_name、template_name 和布尔 calculate_md5。只检查当前动作实际需要的工具；查询或纯外链流程不初始化上传工具。根据宿主已加载的工具说明核对参数；宿主提供真实 initialize/tools/list 时可用于进一步核验，不要求额外检查命令，也不要求宿主暴露原始握手。版本或能力仍无法确认时说明缺项，不编造 schema 或用无关上传试探。

### 动态安装来源

尚未安装时，从 uploader 专用版本接口取得安装元数据，不固定内部 Git 仓库。基址按以下顺序选择：

1. 非空 `ZHIHU_MEDIACLOUD_BASE_URL`。
2. 环境变量未配置时，结构化读取 `~/.zhihu/openapi-config.json` 的同名字段。
3. 文件或字段未配置、null、空字符串时，默认 `https://openapi.zhihu.com`。

只读取基址字段。配置不可读、JSON 无效或地址格式有误时，说明原因并等待修正。基址须使用 HTTPS，去掉末尾 `/` 后请求 `/openapi/mediacloud_skill/version`。版本查询不附带 Access Secret。

使用默认基址查询版本：

```sh
curl -q --proto '=https' --fail --silent --show-error --connect-timeout 5 --max-time 15 https://openapi.zhihu.com/openapi/mediacloud_skill/version
```

设置了媒体 API 基址时使用该值，Windows PowerShell 使用 `curl.exe`。从响应中的顶层 `zhihu-mediacloud-uploader` 对象读取 `version`、`repository` 和 `download_link`。检查版本格式及最低版本要求，只依据此接口确认可用版本和安装来源。仓库的标签或发布记录只用于核对接口已经指定的版本。

- 首选接口返回的固定 tag 或完整 commit 的 `repository`，原样作为一个参数：`npx skills add "{repository}" --skill zhihu-mediacloud-uploader --agent "{agent}"`。仅已确认是全局安装时加 `-g`；项目级安装在已确认项目根执行。`{agent}` 为当前宿主标识。可变分支、裸仓库不作为固定版本安装源。
- repository 不可用时使用同一对象的版本 ZIP `download_link`。为空时说明无可用安装源并停止。下面的 `download_link` 取接口原值，`zip_path` 为 Skill 搜索范围外的临时 ZIP 绝对路径。Windows PowerShell 中先设置同义的 `$DownloadLink` 和 `$ZipPath`。首个参数 `-q` 忽略本机 curl 配置，下载地址和每次跳转都必须使用 HTTPS，下载不附带 Access Secret。下载失败如实报告。

  ```sh
  curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --output "$zip_path" --url "$download_link"
  ```

  ```powershell
  curl.exe -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' `
    --output $ZipPath --url $DownloadLink
  ```
- ZIP 下载成功后，提供文件和目标目录的绝对路径，请用户在临时目录解压并安装完整目录；解压前核对条目，拒绝绝对路径、`..` 路径穿越及符号链接。项目根目录须含 SKILL.md、pyproject.toml、mediacloud_uploader/，名称及各处包版本与本次公告一致。不要自动解压覆盖已有 Skill；已有安装须先按下节备份并整体替换，不能混入旧文件。用户完成后先验收实际安装目录，再按初始化指引加载工具。
- 安装来源缺失或版本低于要求时明确提示依赖尚不可用，保留草稿；不猜仓库地址或降级旧认证。

### 旧版迁移与新版更新

低于最低兼容版本的已有安装使用本节迁移，不加载旧版更新或认证流程：

1. 说明旧版不能用于本业务及不兼容的认证升级，取得此次安装或升级授权。确认当前宿主、安装作用域和实际目录；同一目录被多个宿主共享时说明共同影响，不新增同名副本。
2. 使用上节 uploader 版本接口返回的 `version`、`repository` 和 `download_link`，确认目标满足最低版本要求。版本接口不可用时暂停升级和依赖该版本的上传，保留任务进度。版本和安装来源只从该接口获取，升级后沿用当前的 Access Secret 认证方式。
3. 暂停上传，将当前实际目录完整备份到 Skill 搜索范围之外；符号链接先解析实际目标，不能只备份链接。备份失败不修改原安装。
4. 固定 repository 优先，命令必须能更新已确认的同一目录与作用域；不能限定目标时使用版本 ZIP 备用。ZIP 下载后向用户提供绝对路径，由用户按上述完整目录要求整体替换，保留原安装路径与链接关系，不合并残留旧文件。不能提前宣称安装完成。
5. 替换后先核对 SKILL.md 名称、metadata.version、pyproject.toml 包版本、完整代码目录与目标公告一致，再按新版 mcp-setup.md 的 --version 验证。失败时恢复备份；误写其他目录不直接删除，说明实际位置。恢复失败则停止初始化与上传。
6. 文件验收通过后读取新版 Skill 与初始化指引，复用 CLI 管理的已有 Access Secret，不申请第二份密钥。按下节加载并核对新版 MCP；当前会话工具已就绪时可继续原任务，确需用户重开会话或重启时才暂停，并保留草稿、工程与上传结果。

满足最低兼容版本的已有安装，正常检查、升级授权、备份、安装、恢复及加载后核对复用其新版 references/update.md。缺失依赖的首次安装同样在已有授权范围内，说明用途、来源和目标，不静默升级。用户暂不升级而旧版不满足要求时，只暂停上传及依赖它的发布；已有有效统一凭据时仍可查询、继续文字草稿准备，不为纯查询强制升级。

### 初始化与加载

安装完成不等于工具已就绪。缺少本次所需工具时，先按 uploader 的 `references/mcp-setup.md` 检查当前 MCP 配置、连接状态及可取得的启动错误；未配置才进行 uv 探测、同目录命令验证和注册，已有正确配置则尝试宿主实际支持的加载或重连。不能只引用“不得上传”后直接要求重启，也不把工具未加载说成上传失败。不要运行临时 MCP stdio 客户端，不用 uvx 缓存替代该文档的 uv run --project。

配置、环境或版本变更后，确认宿主已重新连接对应 MCP，且当前操作所需工具和参数可用；旧同名工具仍可见不能证明新版生效。当前会话可用就继续原已授权流程，无需用户重复确认同一准备动作。宿主无法在当前会话加载时，按实际能力提示重开会话或重启；若已尝试仍无工具，排查启动错误，不循环提示重启。这里只暂停依赖上传的步骤。

向用户说明已完成哪些准备、还缺什么以及下一步。需要重开会话或重启时，保留项目 ID、草稿、工程及已成功上传的结果。如果设置了自定义 API 基址，提醒用户在新会话继续使用相同配置。恢复后先检查原进度和工具，继续使用原项目和已上传的结果，从上次停下的地方继续。每次正式发布仍需最后确认。

uploader 与项目请求使用同一份已有 Access Secret，具体接入按 uploader 自身指引处理；AI Works 不复制其认证实现、不保存账号信息。修复初始化不能代替正式发布授权。

## helper

helper 是包含 Python 脚本的 Skill，**不要求 MCP**。读取其完整 SKILL.md、manifest.json，以及任务所需的 detection、protocol、platform-contract、remediation。发现已有安装先复用，检查以下实际能力，不编造最低版本：

- manifest 名称为 zhihu-ai-works-deploy-helper，版本是合法 MAJOR.MINOR.PATCH。检查完整的 `references/` 和 `scripts/`，schema 位于 `references/schemas/`。
- 按该版本 helper 的指引核对工程探测、描述符生成、校验和打包所需的完整文件；协议与生成器来自同一安装目录。
- 工程准备按 helper 自身要求使用 Python、Node/npm 等运行环境；不在 AI Works 中复制其脚本或安装另一套运行组件，不凭目录有 ZIP 就跳过检查。

### 首次安装

从 `https://openapi.zhihu.com/aiworks/publish_config/skill` 动态读取顶层 `latest_version`、`url`、`sha256`、`size`。不把 uploader 的 repository/download_link 协议套给 helper，不固定某个发布包地址。正式安装要求合法版本、HTTPS URL、64 位小写十六进制 SHA-256、正整数字节数且不超过 100 MiB。

下载到 Skill 搜索范围外的临时目录，校验真实大小与 SHA-256。解压前检查 ZIP 路径，不接受绝对路径、`..`、符号链接或重复条目；应只有顶层 zhihu-ai-works-deploy-helper，展开总大小不超过 200 MiB。校验失败不安装、不运行包内脚本。

核对完整目录、manifest 名称与版本及上述能力后，使用已确认宿主和作用域安装本地目录，例如 `npx skills add "<解压后的完整目录>" --skill zhihu-ai-works-deploy-helper --agent "{agent}"`，全局安装才加 -g。不要只复制 SKILL.md，也不要因首次安装而覆盖另一份已存在目录。重新加载当前宿主中的 Skill 后才进入工程准备。

### 已安装版本的更新

按 helper 自身 SKILL.md 先执行：

```sh
python3 <helper-dir>/scripts/check_skill_update.py --skill-dir <helper-dir>
```

此命令随 helper 提供。根据 `status`、`installable` 和 helper 的网络访问说明处理结果。无法检查更新或完成升级时，说明已知原因。已安装版本满足当前任务要求时，可以继续使用。

更新只用本次检查返回的 `remoteVersion`、`url`、`sha256` 和 `size`。执行更新前确认用户已授权、实际目录和安装作用域，并将完整原目录备份到 Skill 搜索范围外。当前 helper 安装器使用 `-g` 指定全局作用域，只有能确认它会为当前宿主替换已备份的实际目录时才使用。否则按首次安装的规则下载和校验完整 ZIP，再按已确认的宿主、作用域和实际目录定向替换。更新后核对名称、版本和完整文件。验收失败时恢复备份，恢复失败则停止工程准备。验收通过后重读 SKILL.md 并重新探测工程，不复用更新前计划或 ZIP。

helper 检查未通过时，按其指引修复或暂停受影响的步骤。需要用户授权的改动，先说明影响并取得同意。
