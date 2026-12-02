# fpgacenter 目录清洗：本地实施与验收

本次范围为本地实施、数据库验证和预览。交接文件中的部署、Search Console 提交、抓取器重启不在本次操作范围内。

## 2026-10-18 增量批次

沿用用户先前确认的本地实施范围及 review 中性展示策略。原件位于 `data/catalog-clean/interim_20261018/`，本次输出单独保存在 `output/catalog-clean/20261018/`。代码快照为 `output/catalog-clean/pre-change-20261018/source-snapshot.zip`。独立验证库 `fpgacenter_catalog_20261018` 从上一轮已验收库克隆，实施前完整备份为 `fpgacenter_pre_catalog_20261018`；原 `fpgacenter` 和上一轮验证库未应用本次增量。

11 张 CSV 计数已核对，685,118 个原始 URL 中新增 91,122 个，旧 URL 无丢失。Excel 变更表及 19,340 条非 keep 主表记录与 CSV 逐格一致，外部 Excel/报告与 ZIP 内副本逐字相同。Stratix V 数据补丁、事实表、生成器、检查器与系列文案全部未变，沿用上一轮 62 页 approved / 3,433 页 review / 20 个特殊码人工内容队列。

新版报告明确提出两条新增重定向需要人工确认：`analog-technologies/DS1312S-2+T&amp;R` 和 `flip-electronics/PCA9675D,112`。本次将其保留原页并加入审核队列；决策在 `scripts/catalog-clean-overrides-20261018.json`，原始 staging 的 action 不变。因此实际指定重定向为 269 条（265 + 6 − 2），有效待审核记录为 14,127 条（14,125 + 2），不把待确认合并伪装为已验收。此前已应用的无 `-2` DS1312S 重定向保留。

11 个新抓取 URL 含未编码 `&#x27;`，URL 的 `#` 会变成 fragment。它们原本均为 review，保留原始审核键，不修复其料号、不生成映射，也不据其改变核心字段。总 URL join 为 685,102 / 685,118 = 99.997665%；另 5 个未匹配 URL 与上一轮相同（4 个 fix 原已改归 ISSI，1 个 review 原已改归 ISSI），不重复移动记录。

审核队列按版本更新，4 个 review → keep 的旧项标记为 `superseded`，不等同于人工批准。覆盖范围外的旧审核项保留；已有人工决定不会被刷新覆盖。批次 manifest 保存受影响队列的旧值及应用后散列，回滚能恢复队列，且检测之后的人为决定或产品编辑并拒绝覆盖。Stratix V 新内容不重新生成或重复导入。

数据库验收通过：原始 staging 共 1,099,016 行，实际字段变更 43,180 条（其余候选记录无差异，未刷新时间）。14,127 个待审核记录以完整产品行散列逐项对照备份，全部未改；11 个 malformed review URL 与 1 个原已迁移的 review URL 仅在验收时定位物理行用于证明未改，没有据此自动重写 URL。3,515 个 Stratix V 均为 Obsolete，错误 ACTIVE 展示为 0；263 个待审生命周期冲突使用中性文案，底层仍有 260 个 active 字段按用户决定保留。717 个非 review ES 已标记，27 个 ES 继续待审；4,951 个非芯片 fix 已在独立分类。新内容 payload 散列全部与上一轮一致。可索引规范产品数为 544,377。

验收期间出现过一次本地 PostgreSQL 读取异常：`XX000`，`base/49434/35412.1` 的 block 148852，对应新验证库的 `CatalogStaging`。原始文件的该页可正常读取 8,192 字节，完整 `verify_heapam('"CatalogStaging"'::regclass, false, true)` 堆及 TOAST 检查返回零问题，当前批次 staging 仍为 1,099,016 行；记录在 `storage-verification.json`。仅在验证库安装了 PostgreSQL 标准 `amcheck` 扩展。该检查没有确定底层读取错误的原因，不等同于已修复操作系统或存储问题；若再现，应停止使用该副本，保留证据并从备份/原始 CSV 重建，不能把一次重试成功当成生产存储验收。抽样 SQL 已改为先按稳定散列选 500 个候选，再关联真实产品并取 200 个，避免为了抽样对全部 68 万条记录进行产品关联；测试强制要求实际得到 200 个可达 keep 记录。

首次生产构建的首页冷查询出现重试后完成。批量导入器现在在字段更新和索引重建之后执行 `ANALYZE "Product"`，本库也已实际刷新查询统计。HTTP 验收区分 Next.js 正常的 `BAILOUT_TO_CLIENT_SIDE_RENDERING` 标记与真正的服务端错误；另有两个边界测试保证不会因允许客户端渲染而漏过错误或库存断言。

最终 HTTP 重跑通过：269 条指定 301，260 个不同目标页，200 个 keep 抽样，首页、新 ES 示例及两条暂缓合并页面均通过。最大分类最后一页为 `/category/power-management?page=11286`，返回 200 且有产品；超范围页返回 404。11 个产品 sitemap 分片共 544,377 URL，无重复、无重定向源，单片不超过 50,000 URL / 50 MB；真实 lastmod 共 41,008 个不同值，无未来时间。重复导入 `interim_20261018` 返回 `changed: 0`。生产构建、相关 ESLint、准备流程边界测试、5 项目录策略测试、2 项 HTML 验收边界测试及含审核决定保护的回滚夹具通过。此后完整 HTTP 重跑未再次出现上述读取错误。

`output/catalog-clean/preview.json` 指向本批已验收环境，所以 `npm run catalog:build` / `npm run catalog:preview` 默认使用 10-18 验证库；也可用以下显式参数切换。预览命令在环境文件缺失或指向原库/远程库时直接拒绝启动，避免环境回退。普通 `.env` 和旧版 `sandbox.env` 没有改动。生产上线仍需单独安排备份、迁移、缓存清理及真实环境存储验收。

还修复了 50,000 URL 分片的内部缓存问题：原始条目 JSON 约 8 MB，超过 Next.js Data Cache 单条 2 MB 限制。现在只在内部缓存 gzip/base64 载荷，公开 XML 和 50,000 URL 分片规则不变，缓存 tag 仍为 `sitemap`。实际 11 片的最大编码后载荷为 329,562 字节；每片首次和重复请求的 XML 逐字相同，544,377 个 URL 及 41,008 个 lastmod 均保持一致，服务日志没有缓存超限警告。验证输出为 `sitemap-cache-verification.json`，复现命令为 `node scripts/verify-sitemap-cache.mjs --out output/catalog-clean/20261018`。50,000 条边界测试为 `node --test scripts/sitemap-cache.test.mjs`。缓存修复后的最终构建成功，82 个静态页面生成用时 4.7 秒，没有超时重试；默认预览启动后已实际检查首页、系列页和本批新增 ES 页面。

复现顺序（备份及首次输出已存在时，不重复创建）：

```powershell
node scripts/catalog-local-sandbox.mjs --date 20261018 --source-env output/catalog-clean/sandbox.env --out output/catalog-clean/20261018
node scripts/catalog-export-inventory.mjs --out output/catalog-clean/20261018 --env output/catalog-clean/20261018/sandbox.env
python scripts/prepare-catalog-clean.py --package data/catalog-clean/interim_20261018 --inventory output/catalog-clean/20261018 --out output/catalog-clean/20261018/prepared --expected-counts output/catalog-clean/20261018/expected-counts.json --hold-redirects scripts/catalog-clean-overrides-20261018.json
node scripts/import-catalog-clean.mjs --env output/catalog-clean/20261018/sandbox.env --prepared output/catalog-clean/20261018/prepared --apply
node scripts/verify-catalog-db.mjs --env output/catalog-clean/20261018/sandbox.env --prepared output/catalog-clean/20261018/prepared --inventory output/catalog-clean/20261018 --backup fpgacenter_pre_catalog_20261018 --out output/catalog-clean/20261018
node scripts/catalog-run.mjs build --env output/catalog-clean/20261018/sandbox.env
node scripts/catalog-run.mjs start --env output/catalog-clean/20261018/sandbox.env
node scripts/verify-catalog-http.mjs --env output/catalog-clean/20261018/sandbox.env --batch interim_20261018 --out output/catalog-clean/20261018
```

Excel/CSV 完整核对使用随应用提供的 Python 运行 `scripts/audit-catalog-handoff.py`（需要 openpyxl），生成本批计数约束及 `handoff-verification.json`。准备流程边界测试为 `python scripts/test_prepare_catalog_clean.py`。新一轮回滚夹具验证为 `node scripts/verify-catalog-rollback.mjs --env output/catalog-clean/20261018/sandbox.env --out output/catalog-clean/20261018`。

只回滚本次增量时，先停止预览服务，再执行以下命令，随后重新构建并启动，确保服务加载恢复后的映射：

```powershell
node scripts/rollback-catalog-clean.mjs --env output/catalog-clean/20261018/sandbox.env --batch interim_20261018 --apply
```

本次没有新建数据库结构迁移；已有联合唯一索引和目录字段来自上一轮。后文为上一轮基础实现及通用策略。

## 本地位置

- 原始交接包展开在 `data/catalog-clean/interim_20261013/`，原件保持不变。
- 源码修改前快照在 `output/catalog-clean/pre-change-20261014/source-snapshot.zip`；同目录保存当前 commit、工作区状态和补丁，包含此前未提交的修改。
- 原始本地数据库为 `fpgacenter`；完整备份为 `fpgacenter_pre_catalog_20261014`；从备份恢复的验证库为 `fpgacenter_catalog_20261014`。
- `output/catalog-clean/sandbox.env` 仅供本地使用，含连接凭据，已被 Git 忽略。原项目 `.env` 未改动。带新字段的代码应使用验证库启动。

## 运行流程

首次准备时运行 `node scripts/catalog-local-sandbox.mjs`，该命令拒绝覆盖已有备份/验证库。它仅接受 localhost PostgreSQL。

```powershell
npm run catalog:inventory
npm run catalog:prepare
node scripts/import-catalog-clean.mjs --env output/catalog-clean/sandbox.env
node scripts/import-catalog-clean.mjs --env output/catalog-clean/sandbox.env --apply
node scripts/catalog-display-export.mjs --env output/catalog-clean/sandbox.env
python scripts/build-stratix-pilot.py
node scripts/import-stratix-pilot.mjs --env output/catalog-clean/sandbox.env --apply
node scripts/verify-catalog-db.mjs --env output/catalog-clean/sandbox.env
node --test scripts/catalog-policy.test.mjs
npm run catalog:build
npm run catalog:preview
```

预览地址为 `http://127.0.0.1:3014`。服务运行时执行：

```powershell
node scripts/verify-catalog-http.mjs --env output/catalog-clean/sandbox.env
```

新验证库先应用数据库结构。源码迁移 `prisma/migrations/20261014_catalog_clean/migration.sql` 包含新增字段/表及产品联合唯一索引；它依赖已有的 `20260831_seo_index_cohorts` 迁移。当前旧本地库未同步那项迁移，因此首次验证库另用 `node scripts/catalog-schema-sandbox.mjs --env output/catalog-clean/sandbox.env` 应用 `output/catalog-clean/schema-sync.sql` 补齐差异，并替换产品身份索引。该辅助命令只允许验证库；结构差异文件不可重复应用。不要对已有生产库盲目执行该本地结构差异文件。不要使用 `db push` 删除库中额外索引。

## 数据门禁及策略

CSV 使用 RFC4180 解析器，所有原始行按 `(batchId, kind, url)` 导入 staging。覆盖率表按厂商 slug 为键。准备阶段检查行数、唯一 URL、URL 编码、301 无环无链和 Stratix V 补丁。实际 URL join 不足 99% 时禁止应用。计划文件有 SHA256 校验；执行前重新检查产品 ID、当前料号和厂商，防止准备后数据库漂移。

核心清洗、记录合并/软删除、301、审核队列与变更日志在单一事务内执行。`catalogState` 区分可浏览记录与 merged/deleted，`status` 继续表示器件生命周期。记录不物理删除。为避免逐行重写文本搜索索引，GIN 索引在事务内按原定义重建；此过程会阻塞该库的产品查询，因此仅在独立验证库运行。生产执行需维护窗口或离线副本发布方案。产品身份使用厂商与 literal PN 联合唯一，允许原厂与转售商保留同码记录；产品路由、旧数据导入及导出游标同步采用该身份。归一化若与同厂商已有料号冲突，合并到实际规范记录。两个已存在的规范目标不在中间 CSV 覆盖内，但被 rename 明确指向；仅解除其旧 duplicateOf 关联，不改厂商、料号、分类或生命周期。重复批次返回 `changed: 0`；同名批次内容变化会拒绝导入，应使用新版本 batchId。后续版本导出也包含旧 URL 的已保存绑定。

这批数据只自动修改 fix 允许字段和可靠生命周期；review 不更新核心字段、生命周期、索引或 ES 标记。用户已确认：242 个 review 生命周期冲突只在展示层改为“Lifecycle status: please verify with RFQ”，数据库字段和待审状态保持不变；生成映射为 `src/data/catalog-review-lifecycle.js`。非芯片 fix 迁入 `Boards, Modules & Accessories`，保留索引并排除 FPGA 推荐。未覆盖记录保留。105 种类型不做未经确认的全量分类映射；这批 4,797 个分类 fix 实际全部为非芯片，可采用上述明确映射。

`low` 生命周期只移除错误 ACTIVE，显示 RFQ 中性文案。未评估记录不生成“在产”描述。Stratix V 全系列按交接策略显示 Obsolete；G 替代码明确写为目录策略，并要求核实原厂状态，避免把替代通知伪装成该 G 码的官方停产通知。

所有前台目录界面隐藏未验证的库存数量和价格，产品 JSON-LD 不生成 Offer、InStock 或库存字段。含通用在产、库存或价格断言的旧供应商描述也在前台隐藏。底层旧描述、库存/价格列保留用于回滚和后台历史查看。

## 内容门禁

交接包缺少 `content/sources/pdn_lists.json`，原生成器无法运行。`scripts/catalog-content/sources/pdn_lists.json` 从提供的 `stratix_v_lifecycle_patch.csv` 还原，仅代表该补丁证据，未冒充重新读取了官方 PDF。恢复了 29 个 PDN1825、1,773 个 PDN2007、414 个 PDN2009 直接停产码，以及替代码关系。

本地生成器把标题上限由原脚本 65 字符收紧为规范的 60 字符。3,495 个有效料号执行逐页 R0–R14 校验和全部两两相似度检查；20 个特殊码进入人工内容队列。生成结果零 FAIL，62 页为 approved，3,433 页出现相似度 WARN，保存为 review。页面只渲染 approved 新内容；review/blocked 的正文和新规格不会发布。每页均已接入 Obsolete/PDN 展示，与内容待审状态分开。

后台 `/admin/catalog-review` 按原因显示清洗 review 队列，并提供受认证保护的 CSV 导出。这里不自动批准统计异常、不自动批准新厂商 review。ES 513 条中 511 条可自动标记，另 2 条随 review 保持原样；这修正了原验收清单要求“513 全标”与“不修改 review”的矛盾。

## Sitemap 与分页

产品 sitemap 包含全部可索引、未合并/未删除的规范产品；不再被 sitemap-only 实验字段排除，但保留现有 noindex/手动排除决定。按厂商 slug、literal PN 稳定排序，50,000 URL 分片；XML 生成器同时检查 50 MB 上限。公开路径为 `/sitemaps/products-N.xml`，旧 `/sitemap/*.xml` 路径仍可用。lastmod 采用真实内容修改时间，缺失时采用该记录创建时间。

分类和厂商页取消固定页数上限。解析合法页码、先核对总数，再查询偏移；超范围返回 404，分页自引用 canonical。分页导航添加十进制分段入口以缩短点击深度。新系列页为 `/series/altera-stratix-v`，有产品分页和产品页返回链接。

## 回滚

先停止预览服务并按逆序回滚内容批次，再回滚清洗批次：

```powershell
node scripts/rollback-catalog-clean.mjs --env output/catalog-clean/sandbox.env --batch stratix_v_content_20261014 --apply
node scripts/rollback-catalog-clean.mjs --env output/catalog-clean/sandbox.env --batch interim_20261013 --apply
```

回滚逐字段恢复旧值和真实日期，重建 301 映射。若记录在批次后又被编辑，拒绝覆盖，需先撤销新批次或人工核对。原始 staging、review 队列及新增厂商/分类保留供审计；如需整个数据库逐字恢复到实施前，使用完整备份克隆恢复。源码快照包含原工作区未提交内容，不能用 `git reset --hard` 丢弃它们。

## 验证输出

2026-10-15 本地最终验收通过：593,996 条输入，URL join 99.999158%；清洗变更日志 369,828 条。227 条指定 301、218 个不同目标页、200 个 keep 抽样及全部示例页通过；编码斜杠无循环。最大分类 `/category/power-management?page=11287` 返回 200，超范围返回 404。11 个产品 sitemap 分片共 544,381 URL，无重复、无重定向源 URL、单片不超过 50,000 URL / 50 MB；lastmod 有 41,024 个不同真实时间，无未来时间。

生产构建、相关源码 ESLint、Prisma schema validate 与 5 项策略边界测试通过。数据库验证确认 3,225 个 review 核心字段完全未改，3,515 个 Stratix V 显示 Obsolete，4,797 个非芯片分类已迁移。清洗和内容批次再次导入均返回 `changed: 0`。三记录回滚夹具验证了字段/时间恢复和“后续编辑不可覆盖”保护；完整备份克隆恢复已实际执行以创建验证库。

- `output/catalog-clean/prepared/manifest.json`：11 表计数、动作分布、join、计划字段及散列。
- `output/catalog-clean/pilot/gate-report.json`：全量内容门禁与待审计数。
- `output/catalog-clean/pilot/manual-content.json`：20 个特殊码。
- `output/catalog-clean/database-verification.json`：数据库规则及 review 前后值校验。
- `output/catalog-clean/http-verification.json`：227 跳转、目标页、200 个 keep、示例页、最后分类页、全部产品 sitemap 校验。

生产部署前需在真实数据库重复 URL join/目标检查、备份与恢复验证，应用上述迁移和代码、重新导出映射、清理缓存。Search Console 提交和人工审核由后续明确授权的发布任务处理。
