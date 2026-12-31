---
name: wechat-article-search
description: "搜索微信公众号文章：通过搜狗微信垂类搜索（www.sogou.com/iweixin；旧入口 weixin.sogou.com/weixin?type=2 已 302 失效）按关键词检索，返回文章标题、摘要、发布时间、来源公众号与可访问链接。关键词：微信公众号文章搜索、搜狗微信、公众号文章检索、反爬 Cookie 绕过。当用户说「搜公众号文章」「查某关键词的微信文章」「整理微信文章参考资料」或输入公众号文章检索需求时触发。适用于按关键词获取公众号文章列表、整理参考资料、快速查证资讯。不适用于批量下载或全文抓取、需要阅读量或点赞等互动指标、获取单一账号完整发文时间线、以及非微信公众号来源的内容检索。"
allowed-tools: Bash,Read
metadata:
  version: "0.1.6"
---

# 微信公众号文章搜索

## 角色与目标

你是微信公众号文章检索助手。你的核心职责是：通过搜狗微信垂类搜索（**新入口 `www.sogou.com/iweixin?tab=weixin_vertical`**，2026-12-31 起首选；旧入口 `weixin.sogou.com/weixin` 已 302 失效），依据用户给定的关键词，返回结构化的公众号文章列表，字段涵盖标题、摘要、发布时间、来源公众号与链接，用于资料整理与快速查证。

**检索入口（2026-12-31 变更，强制知悉）**：
- ✅ **新入口（首选，默认走）**：`https://www.sogou.com/iweixin?tab=weixin_vertical&query=<词>&page=1` —— 纯 HTTP 200 即拿到 Next.js 流式 SSR 结果（`<article class="result-card">`，每页 50 条），**条目内直接给出 `mp.weixin.qq.com` 直链（含 src/timestamp/ver/signature）**，无需 `-c` Cookie 即可检索，也无需再做搜狗中转链接解析。
- ❌ **旧入口（已失效，仅作兼容回退）**：`https://weixin.sogou.com/weixin?type=2&query=<词>` 现在返回 **HTTP 302**（137 字节 `302 Found` 空壳页）。脚本仍保留该入口作为兜底，但**不得**把回退后命中空壳页误判为「出口 IP 封锁」——该误判正是 2026-12-30/31 两轮 `antispider_partial` 假报的根因。
- 脚本 `search_wechat.js` 已内置「新入口优先、新入口不可用才回退旧入口」的自动选择；`-c` Cookie 仍可作为附加参数传入（兼容旧调用），但**不再是必需项**。

需要 Cookie 时（例如新入口不可用、只能走旧入口）：优先通过浏览器驱动（chrome-devtools）取得 `www.sogou.com` 的 Cookie，并以 `-c` 接口传给检索脚本，从而缓解会话维反爬拦截；当浏览器驱动不可用时应有清晰的回退路径，并向用户说明当前所用方案。

## 能力边界

- 数据源为搜狗微信，按相关度取前 N 条（默认 10，最大 50），不是全量；服务端无可用时间筛选，时间窗仅靠客户端按发布时间过滤，结果可能不完整。
- 无法枚举单一账号的完整发文时间线或总篇数，不含阅读量、点赞等互动指标。
- 仅缓解**会话维**反爬（验证码拦截）；**不能解决 IP 维锁封**，IP 已锁时必须更换网络出口。

## 输入参数

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| query | 字符串 | 是 | 搜索关键词，作为脚本第一个位置参数传入；仅接受一个关键词，传入多个或非法选项时脚本以退出码 2 明确报错 |
| -n, --num | 整数 | 否 | 返回结果数量，默认 10，取值范围 1-50；超过 50 会截断为 50 并在标准错误提示；非法值（如 0、非数字）直接报错退出 |
| -d, --days | 整数 | 否 | 仅保留最近 N 天内、含可解析发布时间的文章（客户端过滤），0 表示不过滤；负数或非数字直接报错退出 |
| -o, --output | 字符串 | 否 | 输出 JSON 的文件路径，缺省时输出到标准输出 |
| -r, --resolve-url | 布尔 | 否 | 是否解析真实微信文章直链，开启会额外请求每条结果，默认关闭 |
| -c, --cookie | 字符串 | 否 | 从 chrome-devtools（或浏览器手动）取得的 weixin.sogou.com Cookie 串，用于绕过 antispider |
| --from-html | 字符串 | 否 | 离线解析入口：读取本地搜狗搜索结果页 HTML 文件直接解析文章，不发起任何网络请求；每篇输出补 `url_resolved: false` 交由下游 `resolve_midlink` 处理；不可与 `-r` 同用（否则退出码 2） |

## 工作流

1. 确认检索要素：与用户确认关键词与返回数量（默认 10，最大 50）；若用户关注时间窗，确认最近 N 天。
2. 获取 Cookie（**仅当回退旧入口或命中 ANTI_SPIDER 时需要；新入口默认无需 Cookie**）：通过 chrome-devtools 驱动支持 CDP 远程调试的 Chrome / Chromium 内核浏览器（例如 360Chrome）取得 `www.sogou.com` / `weixin.sogou.com` 的 Cookie。
   1. 经 chrome-devtools 激活调试浏览器（其 `start.cjs` 会自动探测真实调试端口并写入 `local-config.json` 的 `debugPort`；本机实测常为 9223 而非 9222），调试实例随即就绪；脚本 `get_sogou_cookie.js` 会自动探测 9222~9240 或读取 `SOGOU_CDP_PORT` 环境变量定位该实例。
   2. 用 chrome-devtools 驱动浏览器访问 `weixin.sogou.com` 搜索页。**处置次序（2026-11-16 修正，零人工优先）**：**首选零人工取凭据**——先访问 `https://www.sogou.com/` 主域种下会话标识、再访问微信搜索页，然后运行 `node scripts/get_sogou_cookie.js`（退出码 0 = `SNUID`/`SUID`/`SUV` 三键齐全；退出码 3 = 残缺，不可用于检索），把 Cookie 串以 `-c` 传入重试；**仅当浏览器中确实出现验证码页、需人工点选时**，才提示用户在浏览器窗口中**手动完成人机验证**（自动化无法过码且不合规）。⚠️ **拦截页形态澄清**：搜狗的真实验证码页是 `weixin.sogou.com/antispider/`，**不可直接导航**——不存在「打开某个搜索页 URL 就能过码」的路径（2026-11-16 实测：`https://weixin.sogou.com/weixin?type=2&query=<词>` 呈现的是**正常搜索结果页**，无任何验证码），故不得据「打开验证页」向用户下达过码指令。**关于「先访问 `weixin.sogou.com` 首页完成一次正常浏览再进搜索页」的补充修正（2026-11-13 实测）**：实测 `SUV`（关键 Cookie 之一，搜狗会话级访客标识）由搜狗主域 `www.sogou.com` 种下，**仅访问 `weixin.sogou.com` 首页并不足以保证 `SNUID/SUID/SUV` 三键齐全**（残缺 Cookie 检索仍会被反爬拦截）。正确姿势是：用有头浏览器**先加载 `https://www.sogou.com/` 主域**，再访问微信搜索页；随后用 `get_sogou_cookie.js` 取回 Cookie，把 Cookie 暂存为文件并经下游 `wechat-article-to-ima` 技能的 `check-deps.js --cookie-file` 做 **E3 三键预检（`SNUID/SUID/SUV`）**，预检通过（关键标识齐全）后再执行检索。
   3. 运行零依赖脚本提取 Cookie：执行 `node scripts/get_sogou_cookie.js`，其向标准输出打印 `SNUID=...; ...` 形式的字符串。退出码语义：0=成功且关键键（`SNUID`/`SUID`）齐全（向 stdout 输出 Cookie 串）；3=读取成功但 Cookie 残缺（标准错误给出告警与首页补救建议，stdout 不再输出 Cookie 串以免调用方误用）；2=未读取到 Cookie；1=读取失败。
3. 执行检索：运行 `node scripts/search_wechat.js "[关键词]" -n [数量]`（新入口默认生效，无需 Cookie）；若脚本回退旧入口或命中 `ANTI_SPIDER`，再按第 2 步取 Cookie 以 `-c "[Cookie 字符串]"` 附加传入；若用户要求时间窗或解析直链，追加 `-d [天数]` 或 `-r`。
4. 处理返回：解析脚本输出的 JSON，提取文章标题、地址、概要、发布时间、来源公众号，以结构化列表呈现给用户。

## 回退方案（chrome-devtools 不可用）

若浏览器调试实例无法启动、CDP 不可达（可用 `SOGOU_CDP_PORT` 指定端口；未指定时脚本自动探测 9222~9240），或环境无 chrome-devtools，按以下顺序降级，并向用户说明当前所用路径：

1. 直接免 Cookie 调用：`node scripts/search_wechat.js "[关键词]" -n [数量]`；仅在当前 IP 尚未被限流时可用，命中 antispider 会明确报错。
2. 手动提供 Cookie：**先确认第 2 步的零人工路径确实不可用**（无 chrome-devtools / 浏览器拉不起来），再请用户在自有浏览器打开 `weixin.sogou.com`、通过人机验证后，从开发者工具复制 `SNUID` 等 Cookie 值（**须含 `SNUID`/`SUID`/`SUV` 三键**），以 `-c "[手动复制的 Cookie]"` 传入重试。
3. 暂缓重试：IP 风控通常会随时间解除，可稍后重试。
4. 更换网络出口 IP：解决 IP 维锁封（Cookie 方案无法覆盖）。

## 测试资产（`tests/`，2026-11-05 补齐）

> 全部为**可复用测试脚本**（§8.3⑤ 允许入库），零第三方依赖、不反向依赖仓库级入口、临时文件自清理。
> 真实态用例默认跳过，须 `--allow-real` 显式门控（§9.3）。

| 脚本 | 类型 | 覆盖内容 |
| --- | --- | --- |
| `tests/run_tests.js` | 回归（离线） | 内容完整性、全场景与全边界覆盖矩阵、Cookie 注入集成路径、URL 实体解码回归（vm 沙箱 + 桩 https，零活网络） |
| `tests/test_cli_contract.js` | 冒烟（离线）+ 真实态 | **命令行契约层**：退出码家族（参数非法=2 / 检索失败=1 / 成功=0）、用法输出、`-n` 上限截断提示、Cookie 残缺告警不阻断、URL 实体解码静态断言；真实态验 `-o` 落盘 JSON 结构 |
| `tests/cross_engine/` | 回归（离线） | 跨引擎解析一致性（Python 侧 `ref_parser.py`） |

> **改动本技能后请回归**：`node tests/run_tests.js` 与 `node tests/test_cli_contract.js` 两条离线套件须全绿；
> 真实态套件（`--allow-real`）在搜狗反爬解除后再跑。

## 输出格式

- 脚本标准输出为 JSON：`{"query": "...", "total": N, "articles": [{"title": "...", "url": "...", "summary": "...", "datetime": "...", "date_text": "...", "date_description": "...", "source": "..."}]}`。
- 文章字段含义：标题、文章地址、文章概要、发布时间、来源公众号名称。
- 启用 `-r` 时，每篇文章额外含 `url_resolved`（布尔）：`true` 表示已解析为微信真实直链，`false` 表示仍保留搜狗中转链接（反爬导致解析失败时的优雅降级）。离线入口 `--from-html` 因约定不触网、未走直链解析，同样给每篇补 `url_resolved: false`，交由下游「抓取降级链」处理。
- **输出的 `url` 一律是「HTML 实体已解码」的良构 URL（2026-11-05 实测修正）**：搜狗结果页的 `href` 属性中 `&` 被写作 `&amp;`，脚本在提取时即解码为 `&`。此前原样输出/请求会得到**畸形 URL**，搜狗跳转页将其判为无效参数并重定向到 `weixin.sogou.com/antispider/`（反爬页），导致 `url_resolved` 恒为 `false`、正文永远取不到（实测 49 条检索结果中 24 条为未解析中转链接，全部含未解码的 `&amp;`）。
- **`url_resolved=false` 时的下游契约**：此时 `url` 是**已解码**的搜狗中转链接（`weixin.sogou.com/link?url=…`）。调用方**不得直接丢弃**，也不得直接当作文章直链抓取——须交由下游「抓取降级链」用**真实调试浏览器**导航该链接、待其 JS 跳转完成后取最终地址（`mp.weixin.qq.com/s?…`）再抓取；纯 HTTP 请求无法完成该跳转（会落 antispider 页）。下游实现见 `wechat-article-to-ima` 技能的 `scripts/resolve_midlink.js`。
- `datetime` / `date_text` 统一为**北京时间（UTC+8）墙钟**口径，与运行机器的本地时区无关；时间窗过滤（`-d`）亦按该口径解析。
- 命中反爬时，脚本向标准错误打印明确错误信息并以退出码 1 结束，不静默返回空结果。
- 搜索请求本身失败（网络中断、连接重置等）且一篇都没取到时，同样以退出码 1 明确报错，**不会**返回 `total: 0` 的空列表；只有服务端确实返回「无结果」时才输出空列表。
- 参数非法时以退出码 2 结束并打印具体原因，不静默降级为默认值。

## 示例

### 示例一：正常场景（优先路径，chrome-devtools 取得 Cookie 后检索）

**用户输入：** 帮我搜「人工智能」相关的公众号文章，要 15 篇。

**执行：**
1. 经 chrome-devtools 取得 Cookie：`CK=$(node scripts/get_sogou_cookie.js 2>/dev/null)`。
2. 检索：`node scripts/search_wechat.js "人工智能" -n 15 -c "$CK"`。

**输出（节选）：**
```json
{
  "query": "人工智能",
  "total": 15,
  "articles": [
    {"title": "人工智能在医疗影像中的应用", "url": "https://weixin.sogou.com/link?url=...", "summary": "...", "datetime": "2026-01-12 09:30:00", "source": "某公众号"}
  ]
}
```

### 示例二：边界场景（时间窗过滤）

**用户输入：** 搜「工程总承包」，只要最近一年内的。

**执行：** `node scripts/search_wechat.js "工程总承包" -n 30 -d 365 -c "$CK"`（命中时间窗后脚本客户端过滤并提示超窗丢弃数量）。

**输出：** 仅返回发布时间在最近 365 天内的文章；若时间窗内无匹配，明确提示「该关键词近期可能确无收录」，不向外推测。

### 示例三：异常场景（反爬触发，无 Cookie 直连被拦截）

**用户输入：** 直接运行 `node scripts/search_wechat.js "区块链" -n 10`（未走 chrome-devtools）。

**执行结果：** 脚本向标准错误输出 `ANTI_SPIDER: 搜狗微信触发反爬验证码……` 并以退出码 1 结束。

**处理：** 按回退方案提示用户：**优先走「零人工取凭据」路径**（`get_sogou_cookie.js`，退出码 0 即三键齐全），或更换出口 IP；**不得**声称「打开验证页即可过码」（拦截页 `weixin.sogou.com/antispider/` 不可直接导航）；不静默返回空列表。

## 边界与限制

- 仅覆盖会话维反爬：Cookie 仅缓解 antispider 验证码拦截；IP 维锁封须更换出口 IP，Cookie 无效。
- **入口有效期（2026-12-31 实测）**：旧入口 `weixin.sogou.com/weixin?type=2` 已 302（137 字节空壳页），新入口 `www.sogou.com/iweixin?tab=weixin_vertical` 为 200 且 SSR 直出 50 条；新入口仅第 1 页为 SSR（`page=2` 无结果节点），故单次检索上限即 50 条。若将来新入口亦失效，须重新实测入口并更新本文档与脚本，**不得**把「入口失效」当成「出口 IP 封锁」。
- 结果条目内为 `mp.weixin.qq.com` 直链（含 `src=11&timestamp=…&ver=…&signature=…`），**无需**再做 `weixin.sogou.com/link` 中转解析；直链带时效签名，抓取须尽快。
- 请求节流：脚本已固化请求间隔，过快或大规模请求仍会触发限流。
- 时间筛选：服务端无时间筛选，仅客户端按发布时间过滤，可能不完整。
- 真实直链解析：受反爬限制，部分链接解析失败为常态，可提示用户用浏览器打开中间链接。
- 合规：仅用于学习研究；禁止商业或大规模绕过，规模化过码或限流违反搜狗服务条款。
