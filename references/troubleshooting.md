# 排障手册

按症状查，别一行行读代码。

---

## 一、数据抓取

### 净值全是「—」或提示"净值数据抓取失败"

1. 跑 `python scripts/doctor.py`，看第 3 项（净值源）。
2. 可达但仍空 → 代码写错（场外基金是 6 位数字，不要写 ETF 的 6 位代码）。
3. 不可达 → 比较常见的是：
   - 网络/代理拦截：`fund.eastmoney.com` 被限速或需要代理；
   - 接口字段变更：`pingzhongdata` 的变量名改了（如 `Data_netWorthTrend` 消失）。
     这时脚本不会崩，只会缺字段 —— 检查 `funddata.parse_pingzhong` 的 `var()` 名单是否要更新。
4. 缓存导致看到旧数据：`python scripts/report.py --fresh`，或删 `cache/pingzhong/`。

### 实时行情抓不到

`quotes.quote()` 的顺序是腾讯 → 新浪。两者都失败时 `quote` 为 `None`，会进 `gaps`。

- 腾讯批量接口：`https://qt.gtimg.cn/q=sh518800`
- 新浪单只接口：`https://hq.sinajs.cn/list=sh518800`（需要 Referer，脚本已带）

两者都挂的处置：**联网搜索当日涨跌并注明来源**，或如实写"实时数据不可得"。**绝不编数字**。

### 预估不出现

看档案末尾 `gaps`：

| 提示 | 原因 | 处置 |
|---|---|---|
| "今日预估不可用（样本不足或代理无 K 线）" | 新基金共同披露日 < 15，或代理 K 线拿不到 | 写"预估不可用"，只做定性描述 |
| "预估可信度低（相关性 x）" | 代理代表性差（QDII、主动基金） | 不给确定数字，改讲变量 |
| 代理标的错配 | `proxy` 填错（如把港股填成 sh 代码） | 改 `config/watchlist.local.json` 的 `proxy` |

## 二、字段口径疑问

**问：为什么"近20日"和平台上显示的不一样？**
本 skill 的"近20日"是 20 个**净值披露日**，平台常按自然日或按交易日且口径不一。差 1~2 天属正常。

**问：为什么规模环比是 -50% 这种极端值？**
指数基金规模会因大额申赎剧烈波动；主动基金规模骤降还可能是渠道搬家。这是事实，不是错误，
但解读时要说明"规模变化不等于业绩变化"。

**问：为什么分位 60% 但距高点 -33%？**
两个指标看不同窗口。分位是"近三年里有多少天比现在低"，距高点是"离最高点多远"。
三年里如果先暴涨再回落，就会出现"分位不低、距高点很远"。

**问：位置温度能直接当买卖信号吗？**
不能。它是位置，不含趋势和赔率。必须配 `trend` 与 `hint` 一起读，且输出里要保留"非指令"限定。

## 三、邮件

| 退出码 | 含义 | 处置 |
|---|---|---|
| 0 | 已发出 | 仍建议让用户确认收件箱（部分企业邮箱会进垃圾箱） |
| 2 | 配置缺失 | `--save-config` 没跑，或没写 `to` |
| 3 | 发送失败 | 见下 |

**认证失败（多数是授权码问题）**

- 163 / 126：设置 → POP3/SMTP/IMAP → 开启 SMTP → **生成授权码**（16 位字母数字，不是登录密码）。
- QQ：设置 → 账户 → 开启 SMTP → 生成授权码。
- Gmail：必须开两步验证，然后生成**应用专用密码**。
- 企业邮箱：可能要走 587 + STARTTLS，用 `--host` `--port` 指定。

**端口与协议**

| 端口 | 方式 | 说明 |
|---|---|---|
| 465 | SMTP_SSL | 多数国内邮箱 |
| 587 | SMTP + STARTTLS | Office365 / 部分企业邮箱 |
| 25 | 明文 | 基本被封，别用 |

**超时/连接被拒**：公司网络常封 465 出站；换网络或用 587 试试。

**推荐配置**：`<skill>/.mail_config.json` 只保存邮箱、主机和收件人；授权码通过
`FUND_RADAR_SMTP_AUTHCODE` 环境变量提供。Windows 上 `chmod 600` 不能等价替代文件 ACL，
因此不要默认把授权码写入配置。只有明确接受明文存储风险时才使用 `--store-authcode`。

可用环境变量：`FUND_RADAR_SMTP_USER` / `FUND_RADAR_SMTP_AUTHCODE` /
`FUND_RADAR_SMTP_TO` / `FUND_RADAR_SMTP_HOST` / `FUND_RADAR_SMTP_PORT`。

## 四、定时任务（最常见的"为什么没收到"）

**结论先说：WorkBuddy 的自动化是本机调度器，不是云端 cron。应用没在运行 = 任务静默不执行。**

排查顺序：

1. 今日该时段应用是否在运行？（看日程/托盘/日志启动时间）
2. 任务是否被标记 `success=true`？注意：**这只代表"这一轮跑完了"，不代表"邮件已发"**。
   必须看发送脚本的退出码，或看已发送记录。
3. 后台会话是否被裁掉了发信工具？很多宿主会在无人值守会话里移除"对外发送"类工具。
   这就是为什么本 skill 的发信走**本地 SMTP**，而不是 MCP 邮件工具。
4. 要真正无人值守，二选一：
   - 让应用常驻（开机自启 + 关窗口最小化到托盘），并接受"机器必须开着"；
   - 改用系统级计划任务（cron / Windows 任务计划程序），完全不依赖应用。

cron 示例：

```cron
# 每工作日 14:45，抓数 → 渲染 → 发送；日志留档便于复盘
45 14 * * 1-5  cd /path/to/fund-radar && python scripts/run_daily.py --send >> cache/cron.log 2>&1
```

Windows 任务计划：程序填 `python.exe`，参数填 `scripts\run_daily.py --send`，
"起始于"填 skill 根目录。

## 五、编码问题（Windows 常见）

- 脚本已对 stdout 做 `reconfigure(encoding="utf-8")`；若在旧终端仍乱码，先 `chcp 65001`。
- 不要用 `.bat`/`.ps1` 里写含中文的路径参数（编码容易坏），直接在命令行/任务计划里传绝对路径。
- CSV/JSON 一律 UTF-8；Excel 打开 JSON 乱码属正常（它默认 GBK）。

## 六、想改东西时改哪里

| 想改 | 改哪 |
|---|---|
| 持仓 / 代理标的 / 权重 / 类别 | `config/watchlist.local.json` |
| 简报文字与倾向 | `cache/narrative_YYYY-MM-DD.json`（或用 `config/narrative.json` 做常驻） |
| 温度权重与分档 | `scripts/valuation.py` 的权重与 `BUCKETS` |
| 可信度阈值 | `scripts/estimate.py` 的 `reliability` 判定 |
| 回归窗口 | `scripts/estimate.py` 的 `window=60` |
| 相关性阈值 / HHI 分档 | `scripts/portfolio.py` |
| 颜色、版式 | `scripts/render_html.py` 顶部常量 |
| 市场温度计指标 | `scripts/quotes.py` 的 `DEFAULT_MARKET` |
