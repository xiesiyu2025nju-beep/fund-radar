# WorkBuddy 配置教程

这份教程用于把 Fund Radar 安装到个人电脑，并在工作日自动发送持仓简报。不同版本的 WorkBuddy 菜单名称可能略有差异，但检查顺序不变。

## 1. 把仓库交给 WorkBuddy

发送仓库链接：

`https://github.com/xiesiyu2025nju-beep/fund-radar`

如果仓库是 Private，WorkBuddy 必须使用有访问权限的 GitHub 登录态或本机 Git 凭据。仅发送链接不会自动授予权限，也不要把 GitHub Personal Access Token 粘贴进普通聊天。若要给其他用户安装，应在确认个人持仓、邮箱配置和缓存均未入库后，再将仓库设为 Public。

推荐提示词：

```text
请从这个 GitHub 仓库安装 Fund Radar Skill：
https://github.com/xiesiyu2025nju-beep/fund-radar

安装后先阅读 SKILL.md 和 references/workbuddy-setup.md，不要直接发信。
请运行 configure_holdings.py，根据我发送的基金名称自动生成本地清单；
名称无法唯一匹配时列出候选让我确认，不要猜代码，也不要让我手改 JSON；
运行 doctor.py 和单元测试；生成一次不发信的 HTML 简报；
按 references/news-research.md 生成资讯检索计划，打开白名单来源原文并核验发布时间；
不要把搜索摘要、普通自媒体或转发截图写成事实；
最后告诉我检查结果和仍需我提供的信息。
```

安装后应至少能看到 `SKILL.md`、`scripts/`、`config/` 和 `references/`。如果 WorkBuddy 只能读取 GitHub 页面、不能克隆仓库，需要先在电脑上执行 README 中的手动安装命令，再让它打开本地目录。

## 2. 配置持仓

把基金名称发给 WorkBuddy 即可。它应运行 `configure_holdings.py` 自动核对代码、份额类别和可用代理；只有名称无法唯一匹配时才需要你从候选中确认。若知道真实仓位比例，也可以一起提供；否则集中度会按等权估算。

```text
我的持仓是：
- 基金名称一，约占 30%
- 基金名称二，约占 20%
- 基金名称三，约占 50%

请运行 configure_holdings.py 自动生成本机清单。名称有歧义时列出候选让我确认；无法可靠选择代理时留空并跳过盘中预估，不要套用错误ETF。
```

脚本会把个人清单保存为 `config/watchlist.local.json`，用户不需要编辑它。不要改 `watchlist.example.json`，因为示例文件会进入 Git。

## 3. 配置邮箱

先告诉 WorkBuddy 发件邮箱和收件邮箱，不要先给邮箱登录密码：

```text
发件邮箱：yourname@example.com
收件邮箱：yourname@example.com
请配置 SMTP，并先发送一封测试邮件。
```

常见邮箱需要先在网页版设置中开启 SMTP：

- 163/126：设置 → POP3/SMTP/IMAP → 开启 SMTP → 生成授权码
- QQ 邮箱：设置 → 账户 → 开启 SMTP → 生成授权码
- Gmail：开启两步验证后生成应用专用密码

授权码不是邮箱登录密码。建议按下面的优先级处理：

1. 最安全：在本机设置 `FUND_RADAR_SMTP_AUTHCODE` 环境变量，WorkBuddy 只调用它，不读取或复述具体值。
2. 可接受：在 WorkBuddy 提供的本地密钥/Secret 输入框中填写，前提是确认它不会同步到云端或日志。
3. 不推荐：使用 `--store-authcode` 明文写入 `.mail_config.json`。该文件已被 Git 忽略，但本机上仍是明文。

不要把授权码放进 GitHub Issue、README、截图、公开聊天或 `watchlist.local.json`。如果只能在普通对话框中发送，先确认 WorkBuddy 的数据是否仅保存在本机；不确定时不要发送。

配置邮箱地址：

```bash
python scripts/send_mail.py --save-config --user yourname@example.com --to yourname@example.com
```

设置好授权码后发送测试邮件：

```bash
python scripts/send_mail.py --test
```

只有看到退出码 `0`，并且收件箱实际收到邮件，才算配置完成。

## 4. 设置每天 14:35 开始、14:45 左右发送

需要检索资讯时，推荐每个工作日 14:35 启动，给原文核验留约 10 分钟：

```text
请创建一个每周一到周五 14:35 运行的 WorkBuddy 本地定时任务，目标在 14:45 左右发出邮件：
1. 运行 fund-radar 的 report.py 生成当天数据；
2. 运行 news_context.py 生成检索计划；
3. 使用浏览器搜索并打开原文，只采用 sources 配置中的白名单来源；
4. 核对发布主体、发布时间和原文支持的事实，把合格条目标为 verified；
5. 写入当天 narrative，持仓提示必须引用合格 evidence ID；
6. 运行 run_daily.py --send。
如果后台任务没有浏览器或联网能力，不要伪造资讯；保留“没有已核验证据”的状态并发送数据版。
任务失败时保留日志，不要静默重试发送；退出码非 0 时提醒我。
```

14:35 是任务启动时间，不是保证送达时间。目标 14:45 左右送达，仍处于 A 股交易时段。它不是交易信号，也不保证邮件一定在收盘前到达。若只做收盘复盘，可改为 15:10 或更晚。

仅使用 Windows 任务计划程序直接运行 Python 时，脚本可以生成检索计划和发现候选，但不能像 Agent 一样阅读并核实原文；这种模式默认不会把候选资讯写入简报。要自动生成有出处的解读，应使用具备浏览器能力的 WorkBuddy 任务，或接入经过授权的内容服务。

定时任务创建后，要求 WorkBuddy 明确告诉你：

- 任务名称和保存位置
- 使用的 Python 路径
- Skill 的绝对路径
- 日志保存位置
- 最近一次运行时间、退出码和邮件发送结果

## 5. 保证后台任务真的会运行

如果使用 WorkBuddy 自带调度器：

- 打开 WorkBuddy 的开机自启动
- 关闭窗口时选择最小化到托盘，不要彻底退出
- 关闭电脑睡眠，至少保证 14:45 前后处于唤醒状态
- 笔记本要注意合盖睡眠和断网

WorkBuddy 没运行、电脑关机或睡眠时，本地定时任务不会自动在云端补跑。需要更稳定时，改用 Windows 任务计划程序、macOS `launchd` 或 Linux `cron`。

## 6. 上线前验收

让 WorkBuddy 依次完成：

```text
1. 运行 python scripts/doctor.py
2. 运行 python -m unittest discover -s tests -v
3. 运行 python scripts/report.py
4. 运行 python scripts/news_context.py，检查每只基金是否生成三类检索式
5. 用浏览器核验至少一条 S0 原始来源，确认未核验候选不会进入 HTML
6. 运行 python scripts/run_daily.py，只生成不发送
7. 打开 HTML，核对基金名称、代码、净值日期、资讯原文链接和数据缺口
8. 运行 python scripts/send_mail.py --test
9. 手动运行一次 python scripts/run_daily.py --send
10. 告诉我每一步的退出码和输出文件位置
```

不要只看 WorkBuddy 显示“任务成功”。邮件脚本退出码为 `0` 且收件箱收到邮件，才代表发送链路完整。

## 7. 常见问题

- 节假日仍可能触发：工作日调度并不知道交易所休市安排，注意简报中的净值日期。
- QDII 数据滞后：不要把境内代理 ETF 的盘中涨跌当成当天 QDII 净值。
- 数据源可能变更：突然全部为空时先运行 `doctor.py`，不要让 Agent 补写数字。
- 修改持仓后需重跑：把新的基金名称发给 Agent，让它重新运行 `configure_holdings.py`，再先生成一份不发信简报。
- 授权码失效：邮箱改密、撤销授权或安全策略变化后，需要重新生成授权码。
- 没有真实权重：HHI 和类别敞口只能按等权显示，不代表账户实际风险占比。

更详细的故障处理见 [troubleshooting.md](troubleshooting.md)。
