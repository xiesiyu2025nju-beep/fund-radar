# Fund Radar（基金雷达）

把自己的基金名称发给 Agent，Fund Radar 会自动建立本机清单、抓取公开净值和可用代理行情，整理成一份可以直接查看或发到邮箱的持仓简报。

它适合做每日复盘：今天大致发生了什么、基金处在自己的什么历史位置、几只基金近期是否在承受相似风险。它可以一定程度预测当天收益，也不会替你下单。

## 能看到什么

- 最新净值和披露日期
- 近一周、20 日、60 日、今年以来、近 1 年和近 3 年收益（历史不足时显示为不可得）
- 最大回撤、距历史高点、历史分位和位置温度
- 代理标的盘中行情，以及带可信度和回测结果的机械估算
- 基金实际净值相关性、代理风险因子相关性、类别敞口和集中度
- 来自监管机构、交易所、基金公司和白名单财经媒体的已核验资讯与原文链接
- 一封适合手机阅读的 HTML 邮件简报

QDII、主动基金或代理相关性不足时，简报不会硬给精确估算。代理行情只是参考，不等于基金当日净值。

## 用 WorkBuddy 安装（推荐）

把仓库链接发给 WorkBuddy：

`https://github.com/xiesiyu2025nju-beep/fund-radar`

当前仓库如果保持 Private，WorkBuddy 必须登录到有权限的 GitHub 账号，或在本机使用已授权的 Git 凭据，才能读取和安装。不要把 GitHub Personal Access Token 直接发在普通聊天里。若以后希望任何人都能通过链接安装，需要先确认仓库里没有个人持仓和邮箱配置，再把仓库改为 Public。

可以直接复制下面这段话，再把基金和邮箱换成自己的：

```text
请安装并配置这个 Skill：
https://github.com/xiesiyu2025nju-beep/fund-radar

我的基金是：
- 国泰黄金ETF联接A
- 永赢先锋半导体智选混合C
- 南方纳斯达克100指数(QDII)A
- 南方红利低波50ETF联接A
- 泰康香港银行指数C

请运行 configure_holdings.py 自动核对基金代码并生成本地清单；无法唯一匹配时再让我从候选中确认，不要猜代码，也不要要求我手改 JSON。
发件邮箱和收件邮箱都是：你的邮箱地址
请设置为每个工作日 14:35 开始运行，目标在 14:45 左右发送邮件。
生成数据后先按 evidence 文件里的检索计划搜索资讯，只打开监管机构、交易所、基金公司官网、
财联社和第一财经等白名单来源；核对原文和发布时间后再写入简报。搜索摘要不能当证据。

先不要直接开始长期运行。请依次完成环境体检、生成一次简报、发送一封测试邮件，
把检查结果、定时任务位置和失败日志位置告诉我。
```

14:35 启动是为了给资讯检索和原文核验留出时间，目标在 14:45 左右送达。A 股还没收盘，收到后仍有时间核对信息。若只想收盘复盘，可以改成 15:10 以后。

完整的配置步骤、邮箱授权码和后台运行注意事项见 [WorkBuddy 配置教程](references/workbuddy-setup.md)。

## 邮箱授权码怎么处理

SMTP 发送需要邮箱授权码（或 Gmail 应用专用密码），不是邮箱登录密码。

推荐做法是让 WorkBuddy 只保存邮箱地址，把授权码放到本机环境变量 `FUND_RADAR_SMTP_AUTHCODE`。不要把授权码写进 GitHub、README、持仓清单或截图。只有在个人可信电脑上、并且能接受本机明文保存风险时，才使用 `--store-authcode`。

## 自动运行前要确认

- 电脑在定时点必须开机、联网且没有睡眠。
- 如果使用 WorkBuddy 自带定时任务，WorkBuddy 要开机自启并在后台运行；退出应用后任务不会执行。
- 先发送测试邮件，确认没有进垃圾箱，并检查脚本退出码是否为 `0`。
- 工作日不等于交易日。节假日可能没有新净值，简报应保留数据日期，不要把旧数据当成当天数据。
- 没填真实仓位权重时，组合集中度只能按等权估算。
- QDII 净值通常滞后 T+1～T+2，盘中代理只反映隔夜海外市场和境内交易价格。

## 手动安装

需要 Python 3.9 或更高版本。

```bash
git clone https://github.com/xiesiyu2025nju-beep/fund-radar.git
cd fund-radar
pip install -r requirements.txt
```

直接用基金名称生成本机清单：

```powershell
python scripts\configure_holdings.py "国泰黄金ETF联接A" "永赢先锋半导体智选混合C"
python scripts\doctor.py
python scripts\report.py
python scripts\news_context.py
python scripts\render_html.py
```

生成但不发邮件：

```bash
python scripts\run_daily.py
```

生成并发送：

```bash
python scripts\run_daily.py --send
```

`config/watchlist.local.json`、`config/sources.local.json`、`.mail_config.json`、`.env` 和 `cache/` 都已被 Git 忽略，不会随正常提交上传。

## 目录

```text
fund-radar/
├── SKILL.md                  # Agent 使用说明
├── config/                   # 持仓与解读配置示例
├── scripts/                  # 抓数、计算、渲染、发信和每日任务
├── references/               # 指标口径、写作规范、WorkBuddy 教程和排障
├── examples/                 # 可复现示例
├── tests/                    # 核心计算测试
└── CHANGELOG.md              # 每次修改记录
```

## 数据和口径

净值、规模、资产配置和基金经理信息来自天天基金公开页面；盘中行情和日 K 来自腾讯行情，失败时降级到新浪行情。详细计算方法见 [methodology.md](references/methodology.md)。

有三点需要一直保留在简报里：

1. 代理标的涨跌不等于基金净值涨跌。
2. 位置温度描述的是历史位置，不是 PE/PB 估值，也不是买卖信号。
3. 相关性描述近期共同波动，不等于底层持仓重合。

## 与 zhengxi-views 的关系

本项目沿用了 [zhengxi-views](https://github.com/lyra81604/zhengxi-views) 的公开数据抓取思路，并在本地实践中补充了历史位置、盘中回归诊断、组合风险、HTML 简报和 SMTP 发信。原项目的版权与许可声明已保留在 [LICENSE](LICENSE) 中。

## 免责声明

本项目只做公开数据整理和机械计算，不构成投资建议。公开数据可能延迟、缺失或出错，请以基金公司正式披露为准。

资讯部分采用“候选—核验—引用”三段式：脚本可以为任意基金生成检索计划，并可选通过 Brave Search API 发现财联社、第一财经、监管机构、交易所和基金公司官网中的候选链接；搜索摘要不算证据，只有打开原文核实过的条目才会显示在简报中。详细规则见 `references/news-research.md`。

## License

[MIT](LICENSE)
