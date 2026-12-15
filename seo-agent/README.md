# SEO agent(只读阶段)

自动发现站点的 SEO 问题和流量机会,每次运行产出一份周报。这个阶段**只读不写**:不会修改站点上的任何内容。

## 一次运行做什么

| 步骤 | 做什么 | 用不用模型 |
|---|---|---|
| `sitemap` | 读取全部 sitemap,把每个 URL 入库并按类型分类,记录新增/消失 | 否 |
| `crawl` | 按页面类型抽样抓取(固定样本 + 轮换样本),提取 title、description、canonical、H1、结构化数据、正文等信号 | 否 |
| `gsc` | 拉取 Search Console 近 28 天与前 28 天的数据,并抽查无曝光页面的索引状态 | 否 |
| `detect` | 规则引擎产出发现;同类页面普遍存在的问题合并成一条 | 否 |
| `llm` | 查询意图分类(规则先判,剩余的交给便宜模型);本周要点(最强模型,只读取前 24 条发现) | 是,可选 |
| `report` | 生成 `reports/<日期>.md`、`reports/latest.md` 和 `reports/findings.json` | 否 |

没有 Search Console 授权或 API key 时,对应步骤自动跳过,其余照常运行。

## 运行

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python -m seo_agent run
```

只跑部分步骤(例如不重新抓取,只重新检测和出报告):

```bash
.venv/bin/python -m seo_agent run --steps detect,report
```

每周自动运行(crontab,周一 03:17):

```bash
17 3 * * 1 cd /path/to/seo-agent && .venv/bin/python -m seo_agent run >> data/run.log 2>&1
```

## 接入数据源和模型

全部通过环境变量,不写进配置文件:

| 变量 | 用途 |
|---|---|
| `GSC_SERVICE_ACCOUNT_JSON` | Google 服务账号 JSON 文件的路径。需要在 Search Console 的“设置 → 用户和权限”里把该服务账号的邮箱加为受限用户(只读即可) |
| `DEEPSEEK_API_KEY` | L1、L2 层 |
| `OPENAI_API_KEY` | L3 层 |

`config.yaml` 里还需要确认三处:

- `gsc.property`:资源是网域资源写 `sc-domain:fpgacenter.com`,是网址前缀资源写 `https://fpgacenter.com/`。
- `llm.tiers`:模型 ID 按两家当前文档核对;`L3` 的 `model` 留空时自动降级到 L2。
- `llm.prices`:按官方价格页填写(美元 / 百万 token)。不填只记 token,预算由 `daily_token_cap` 兜底。

## 降本机制

- 发现问题全部靠规则,不花 token。
- 同一输入的模型调用结果存本地缓存,重复运行不重复付费。
- 固定指令放在 system 消息里作为稳定前缀,以命中平台的缓存价。
- 便宜模型输出不合格(非 JSON 或未通过校验)时重试一次,再升级到上一层;提供方报错时自动换层。
- 每日预算到顶就停止调用,报告照常生成。
- 每次调用都记入 `llm_calls` 表,周报末尾有花费明细。

## 三条设计原则

1. **事实和假设分开。** 每条发现都标了依据:`fact` 是客观可核对的(打不开、被禁止收录、canonical 指向别处、Google 明确说未索引);`heuristic` 是基于经验阈值的判断(偏长、偏薄、偏慢、相似)。报告分两节呈现,后者必须用 Search Console 数据确认后才动手。第二阶段的自动修复只应消费前者和已被验证的后者。
2. **抽样结论必须带范围。** 抽样的页面类型不报裸数字,报“推算约 N 页,95% 置信区间 A–B”。概览表里同时写明“没发现”能排除多大规模的问题。
3. **不知道就写不知道。** 没接 Search Console 时,报告开头明说无法判断收录和流量;Search Console 行数触顶、页面级数据只覆盖部分点击时,也会写出来。

## 检测项

抓取侧(事实):无法访问、跳转、sitemap 内 noindex(含 `none`、`googlebot` 专用 meta、`X-Robots-Tag` 响应头)、canonical 缺失/指向别处/写在 `<head>` 外/多个互相矛盾、title 和 description 缺失或重复、H1 缺失或多个、结构化数据缺失或无法解析、图片缺 alt、被 robots.txt 屏蔽、sitemap 的 lastmod 全相同、sitemap 大幅变动、固定样本的关键信号较上次变化。

抓取侧(假设):title 和 description 偏长偏短、首字节慢(3 次测量取中位数)、正文近重复(用完整正文精确确认)、单页自有正文明显少于同类、整类页面自有正文很少。

搜索侧(需要 Search Console):各类型的索引率(随机抽查,可推算全量)、Google 改选规范网址、排名 8–20 位的高曝光查询、排名靠前但点击少于预期、点击下滑超过全站走势、多个页面争同一查询。

阈值都在 `config.yaml` 的 `rules` 和 `gsc` 下。

## 怎么验证的

```bash
.venv/bin/python -m pytest -q
```

| 验证对象 | 参照物 | 方法 |
|---|---|---|
| 检测的漏报和误报 | 预埋了已知缺陷的本地假站点(`tests/fakesite.py`) | 跑完整流程,要求发现的集合与预埋的集合完全相等;站点里同时放了一批“看起来像问题但不是”的页面 |
| 抽样估计 | 已知缺陷数量的模拟总体 | 用真实抽样器抽样,统计置信区间包含真值的比例 |
| robots.txt 匹配 | Protego(Scrapy 使用的实现) | 7600 个随机规则与路径组合逐一比对,加上线上 robots.txt 的 115 个用例 |
| Search Console 调用 | Google 官方的接口描述文件(`tests/fixtures/gsc-discovery.json`) | 本地模拟服务按该文件校验每个请求的路径、字段、取值;认证走真实的 google-auth 库 |
| 模型调用 | 本地的 OpenAI 兼容服务 | 走真实的 openai SDK,核对两家的请求参数、鉴权头、用量字段和计费 |
| HTML 解析 | 真实浏览器的渲染结果 | `tools/render_check.py`,见下 |
| 内容通道:表格读法 | Chromium 的表格布局(`tests/tools/table_boxes.js`) | 让浏览器排版同一段 HTML,从单元格在屏幕上的位置反推网格,与解析器的网格逐格比对:120 张随机跨行跨列表,加上两份官方文件的全部表格(快照在本地时) |
| 内容通道:取数 | 编造的厂商、系列和两份文件(`tests/lanefixtures.py`),由假门户按真实接口提供,PDF 是真生成的 | 往里注错,要求每种错都进不了事实表:两处数字不一致、网页与 PDF 不一致、定位偏一行、定位偏一列、合计对不上、快照被改、来源未登记、表格缺格、键重复 |
| 内容通道:检查本身有没有用 | 故意改坏的实现 | 把解析器的跨行处理去掉、把读数函数改成丢掉千分位之后的数字,要求后面的检查自己发现,事实表里不留一条受影响的数 |
| 内容通道:第一个真实系列 | 试跑时从另一版印本(2015、2022 年的 PDF)取的数 | Cyclone V E 的 10 个型号全量取数,与试跑的 196 个值逐一比对 |

解析器与浏览器的交叉核对需要联网和 Node 版 Playwright,不在自动测试里,手动运行:

```bash
.venv/bin/python tools/render_check.py --per-type 5
```

**尚未在真实环境验证的部分**:真实的 Search Console 账号返回的数据形态、DeepSeek 和 OpenAI 的线上接口。两者目前都只对着按官方定义搭的模拟服务测过,接入真实凭据后的第一次运行应当人工核对。

## 内容通道(第二阶段,通道 D):事实表

第二阶段的设计见 `docs/phase2-design.md` 和 `docs/phase2-flow.md`。内容通道已经搭好的是流程图图 10 里
由规则做的那一半:**从厂商官方文件里取数,做成一个系列的事实表**。模型只提议"这个数印在哪份文件的哪张表、
哪一行、哪一列",数值由规则读出;读不出、对不上的一律不进表。

```bash
python -m seo_agent.content_lane fetch CV-51001        # 给登记表里的一份官方文件拍快照,并与登记的版次、校验和比对
python -m seo_agent.content_lane tables CV-51001       # 列出这份文件里的表
python -m seo_agent.content_lane table CV-51001 "Package Plan for Cyclone V E Devices"   # 按规则读到的样子打印一张表
python -m seo_agent.content_lane facts content/families/altera-cyclone-v-e --write        # 生成事实表
```

| 文件 | 内容 | 谁写 |
| --- | --- | --- |
| `content/registry/sources.yaml` | 来源登记表:官方域名、每份文件的网址、版次、校验和、是否已登记 | 人登记(`proposed` 改 `registered`) |
| `content/registry/page_types.yaml` | 哪类页面用"事实表加模板"、内容块清单 | 人 |
| `content/families/<系列>/family.yaml` | 系列、用哪几份文件、基础型号怎样拆成参数 | 人 |
| `content/families/<系列>/locators.json` | 每条事实印在哪里、要算的合计、必须成立的关系(任务 T10 的输出格式) | 模型提议,现在这份是手写的 |
| `content/families/<系列>/confirmations.yaml` | 懂器件的人对读图事实和推断的确认 | 人 |
| `content/families/<系列>/facts.json` | 事实表:每条事实的值、出处原文行、PDF 里的同一行、成立的关系 | 规则生成 |

一条事实进表之前要过的检查,全部是规则:

1. **来源**:文件在登记表里、网址在厂商官方域名上、本地快照的校验和与版次等于登记值、文件里出现这个系列的名字、
   已由人登记。有一条不满足,整张表标为草稿(`sources_accepted: false`),不得发布;校验和不对的快照根本不读。
2. **唯一命中**:按表名、行名、列头路径定位,必须恰好命中一行一格。表格按浏览器的表格模型展开成网格
   (跨行跨列的格子占满它覆盖的每个位置);填不成矩形的表不读;一张表印成几段(几段表头)的按段读。
3. **类型和单位**:整数、数字、文字各有读法,"—"只在声明了可缺省时才算"不提供";声明的单位必须印在表名、行名或列头里。
4. **两处一致**:声明了第二处出处的,两处读出的值必须相同。
5. **第二份印本**:同一版文件的官方 PDF 里,这张表的每一行必须在同一个表名下按顺序找到。HTML 网格拼错了就对不上。
6. **关系**:定位清单里写明的关系(寄存器数 = ALM × 4、各 I/O bank 之和 = 封装总数、成员最大值 = 各封装最大值……)
   不成立时,关系里提到的事实全部出表,由它们算出的合计一并出表。
7. **确认**:从图里读的、以及提议者自己声明的推断,先进表但标"待确认";确认记录绑定值和文件校验和,文件换版后要重新确认。

事实的级别由定位清单决定:定位里用到了型号参数(成员代码、硬核选项)的是器件级,否则是系列级。

官方文件是厂商的版权内容,快照放在 `data/sources/`,不进仓库;仓库里只有登记表(网址、版次、校验和)和取出的事实。

## 数据

所有状态在 `data/seo.db`(SQLite)。`findings.json` 里每条发现带 `lane` 字段(`data` / `code` / `content`),标明下一阶段应由哪条通道去修,是第二阶段自动修复的输入。
