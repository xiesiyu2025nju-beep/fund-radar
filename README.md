# 基金雷达 · Fund Radar

> 把「我这几只基金现在在哪、今天大概怎么走、几只是不是在一起赌同一个东西」算清楚。
> 一个纯数据、可复核、能直接发邮件的基金监测 Skill（WorkBuddy / Claude Skill 兼容格式）。

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](requirements.txt)

---

## 它解决什么问题

大多数"基金助手"给你的是复述：今日净值多少、近期涨了多少。
真正做决策前想知道的其实是另外三件事：

| 问题 | 这个 skill 的回答方式 |
|---|---|
| **现在在哪？** | 近一周/20日/60日/今年以来/近1年/近3年收益、最大回撤、距历史高点、近1年与近3年净值分位、位置温度（0~100 五档） |
| **今天大概怎么走？** | 用跟踪标的的盘中涨跌 + 近 60 日滚动一元回归，给出预测参考带、相关性、滚动回测与可信度；低可信度不展示精确数字 |
| **几只是不是同一类风险？** | 代理标的日收益的风险因子相关性、集中度 HHI、类别敞口；不把相关性冒充持仓重合度 |

再加两条工程上的能力，让它能真正跑在生产里：

- **一键渲染邮件安全的 HTML 简报**（涨红跌绿、内联样式、窄屏自适应）；
- **本地 SMTP 直发**，不依赖任何 MCP 邮件工具——定时/无人值守环境里也能把信送出去。

## 和 zhengxi-views 的关系

本项目是把 [zhengxi-views](https://github.com/lyra81604/zhengxi-views) 的「数据抓取 + 净值解析」能力，
与本地实践中长出来的**历史位置 / 盘中回归诊断 / 组合风险 / 简报与发信**几块拼在一起，做成一个独立的、
面向持仓监测的 skill。

- **不复制**原仓库的语料与方法论文本（那些内容的版权归原作者），只把它作为**可选联动**：
  装了 zhengxi-views 时，可以用它检索基金经理的公开观点、做「言行对照」并写进简报；
  没装也完全可用，只是少一层观点解读。
- 天天基金 `pingzhongdata` 的解析思路同样来自该仓库，这里做了单文件内聚与容错处理。

## 快速开始

```bash
git clone <本仓库>
cd fund-radar
python --version                         # 需要 Python 3.9+
pip install -r requirements.txt

cp config/watchlist.example.json config/watchlist.local.json   # 改成自己的持仓
python scripts/doctor.py                                       # 体检

python scripts/report.py                    # 备齐数据（打印 Markdown 档案 + 写 cache/）
python scripts/render_html.py               # 渲染 HTML 简报
```

Windows PowerShell 复制清单可使用：

```powershell
Copy-Item config\watchlist.example.json config\watchlist.local.json
```

想每天自动收到邮件：

```bash
python scripts/send_mail.py --save-config --user you@163.com --to you@163.com
# 将授权码放入 FUND_RADAR_SMTP_AUTHCODE 环境变量，不进入命令历史或仓库
python scripts/send_mail.py --test          # 先自检
python scripts/run_daily.py --send          # 抓数 → 渲染 → 发送，一条命令
```

配合 cron（不依赖任何应用常驻）：

```cron
45 14 * * 1-5  cd /path/to/fund-radar && python scripts/run_daily.py --send
```

## 目录结构

```
fund-radar/
├── SKILL.md                  # Skill 行为指令（WorkBuddy / Claude 读取）
├── README.md
├── skill.yml                 # Skill 清单
├── requirements.txt
├── config/
│   ├── watchlist.example.json    # 自选清单示例（复制成 watchlist.local.json）
│   └── narrative.example.json    # 简报「解读层」示例
├── scripts/
│   ├── doctor.py             # 体检：依赖 / 数据源 / 清单 / 邮件
│   ├── report.py             # 主入口：备齐全部数据（Markdown + JSON）
│   ├── funddata.py           # 净值与位置指标（天天基金公开接口）
│   ├── quotes.py             # 实时行情与日 K（腾讯 → 新浪降级）
│   ├── estimate.py           # 今日预估：滚动一元回归 + 区间 + 可信度
│   ├── valuation.py          # 位置温度（历史位置，不是 PE）
│   ├── portfolio.py          # 相关性矩阵 / 集中度 / 类别敞口
│   ├── render_html.py        # 数据 + 解读 → 邮件安全 HTML
│   ├── send_mail.py          # 本地 SMTP 直发
│   └── run_daily.py          # 一键：抓数 → 渲染 → （可选）发送
├── references/
│   ├── methodology.md        # 指标口径与模型数学
│   ├── briefing.md           # 简报写作规范与模板
│   └── troubleshooting.md    # 排障手册
├── examples/                 # 固定虚构 fixture 与可复现 HTML 示例
├── tests/test_core.py        # 可执行核心计算测试
├── .github/workflows/tests.yml # Python 3.9/3.12 持续集成
└── evals/evals.json          # 行为评测样例
```

本地验证：

```bash
python -m unittest discover -s tests -v
```

## 数据口径

| 数据 | 来源 | 说明 |
|---|---|---|
| 净值 / 累计净值 / 规模 / 资产配置 / 经理 | 天天基金 `fund.eastmoney.com/pingzhongdata/{code}.js` | 官方披露值；A 股基金当晚更新 |
| 盘中实时 / 日 K | 腾讯 `qt.gtimg.cn`、`web.ifzq.gtimg.cn`，失败降级新浪 | 指**跟踪标的**（ETF/LOF/指数），不是基金本身 |
| 相关性 | 代理标的日收益，近 90 日 | 用于识别同源风险 |

三条必须记住的口径：

1. **代理涨跌 ≠ 净值涨跌**：联接基金留有现金、有申赎与费率影响，实际净值会偏离。
2. **预估是机械拟合**：参考带来自历史回归残差，并附最多20次逐点向前回测；它不是收益保证，低可信度和 QDII 不展示精确数字。
3. **位置温度不是估值**：它是"在历史区间中的位置"，位置低不等于便宜。

详见 [`references/methodology.md`](references/methodology.md)。

## 设计取舍

- **只依赖 `requests`**：不引入 pandas/numpy。上百个数据点的一元回归用纯 Python 足够，且装得上比算得快更重要。
- **数据与解读分离**：`report.py` 出 JSON（事实），`narrative.json` 写判断，`render_html.py` 拼装。
  数字永远不会被手抄一遍，AI 也没机会"顺手改一个数"。
- **失败降级而非崩溃**：每个数据源失败都返回 `None` 并进 `gaps` 清单，简报照常出，缺口明确写出来。
- **发信不依赖 MCP**：无人值守环境里 MCP 工具常被裁剪，本地 SMTP 是唯一可靠的兜底。

## 局限（先说清楚）

- **不覆盖 QDII 的净值时滞**：只能提示"滞后 T+1~T+2"，预估对 QDII 基本不可用。
- **不抓持仓穿透**：组合层面的行业集中度只能按你填的 `asset_class` 粗分，不做底层股票穿透。
- **不提供 PE/PB 估值**：场外基金无统一口径，指数 PE 依赖付费或不稳定数据源，故只描述历史位置。
- **主动基金只能近似**：代理标的与主动基金的偏离就是 alpha，模型会低估这部分不确定性。
- **不是投资建议**：所有输出都是公开数据的机械整理。

## 免责声明

本项目仅用于研究与学习辅助，**不构成投资建议**，不预测未来涨跌，不承诺收益。
基金有风险，投资须谨慎。数据来自公开渠道，可能存在延迟、缺失或错误，请以基金公司官方披露为准。

## License

[MIT](LICENSE)。第三方语料与数据的权利归各自权利人所有（见上文「和 zhengxi-views 的关系」）。
