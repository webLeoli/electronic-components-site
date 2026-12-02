# FPGACenter 生产安全蓝绿上线清单（零锁表、10 秒可回滚）

> 目标：将本地已验收的 `catalog-clean`（清洗库 `fpgacenter_catalog_20261018`，已预置 3 个 `indexable DESC` 复合 B-Tree 索引）+ 全站技术/内容 SEO、`/rfq?*` 抓取保护与根型号矩阵代码修复安全同步到生产 VPS，**彻底避开在生产库直接跑 `prisma db push` 或全表导入脚本导致的锁表/报错风险**。

---

## 一、 上线前人工确认（只需 3 分钟）

1. **核实联系方式真实性**：确认 [src/app/contact/ContactForm.js](../src/app/contact/ContactForm.js) 中的电话、WhatsApp、深圳/香港地址及 [src/app/about/page.js](../src/app/about/page.js) 的公司信息是否 100% 为您真实在用信息；若有占位信息，上线前先改为真实信息或删掉未启用项。
2. **确认本次本地测试全通过（42/42 测试通过）**：
   ```powershell
   cd D:\脚本案例\electronic-components-site
   node --test scripts/seo-fixes.test.mjs scripts/catalog-policy.test.mjs scripts/growth-regression.test.mjs scripts/blog-discovery.test.mjs scripts/sitemap-cache.test.mjs scripts/catalog-http-checks.test.mjs
   ```

---

## 二、 阶段 1：本地导出已验证的干净目录库（在 Windows 本机执行）

不要把 110 万行临时表 `CatalogStaging` 导上去，只导出线上真正运行需要的表，压缩包体积极小且恢复极快：

```powershell
# 1. 运行内置导出脚本（自动读取本地验证库配置并调用 D:\sql-data\bin\pg_dump.exe，不在终端暴露连接凭据）
node scripts/export-release-dump.mjs

# 2. 上传到 VPS（替换 user@your-vps-ip 为真实服务器地址）
scp D:\脚本案例\electronic-components-site\output\fpgacenter_catalog_release.dump user@your-vps-ip:/tmp/
```

---

## 三、 阶段 2：在 VPS 创建新库并导入业务数据（线上零中断）

登录 VPS 执行：

```bash
# 1. 先给当前线上生产库做一份完整热备（30 秒内完成，万一异常随时还原）
pg_dump -U postgres -d fpgacenter -Fc -f /tmp/fpgacenter_prod_backup_$(date +%F).dump

# 2. 单独导出线上真实的业务与内容数据（询盘、联系、管理员、博客、后台配置）
pg_dump -U postgres -d fpgacenter --data-only --column-inserts \
  -t '"RfqSubmission"' -t '"ContactSubmission"' -t '"AdminUser"' \
  -t '"BlogPost"' -t '"BlogCategory"' -t '"AdminSetting"' \
  -f /tmp/fpgacenter_prod_live_data.sql

# 3. 旁路新建数据库 fpgacenter_v2（此时老站仍在跑 fpgacenter，0 影响）
createdb -U postgres fpgacenter_v2
psql -U postgres -d fpgacenter_v2 -c 'CREATE EXTENSION IF NOT EXISTS pg_trgm;'

# 4. 导入干净目录库 + 回填线上真实询盘/博客/管理员数据
pg_restore -U postgres -d fpgacenter_v2 --no-owner --no-privileges /tmp/fpgacenter_catalog_release.dump
psql -U postgres -d fpgacenter_v2 -f /tmp/fpgacenter_prod_live_data.sql

# 5. 重置自增序列并刷新统计信息，防止新增询盘/文章主键冲突
psql -U postgres -d fpgacenter_v2 <<'SQL'
SELECT setval(pg_get_serial_sequence('"RfqSubmission"', 'id'), COALESCE((SELECT MAX(id) FROM "RfqSubmission"), 1));
SELECT setval(pg_get_serial_sequence('"ContactSubmission"', 'id'), COALESCE((SELECT MAX(id) FROM "ContactSubmission"), 1));
SELECT setval(pg_get_serial_sequence('"AdminUser"', 'id'), COALESCE((SELECT MAX(id) FROM "AdminUser"), 1));
SELECT setval(pg_get_serial_sequence('"BlogPost"', 'id'), COALESCE((SELECT MAX(id) FROM "BlogPost"), 1));
SELECT setval(pg_get_serial_sequence('"BlogCategory"', 'id'), COALESCE((SELECT MAX(id) FROM "BlogCategory"), 1));
SELECT setval(pg_get_serial_sequence('"AdminSetting"', 'id'), COALESCE((SELECT MAX(id) FROM "AdminSetting"), 1));
ANALYZE;
SQL

# 6. 幂等同步已发布文章关联料号（替换 noindex/转售商占位）并补全实验状态配置
node scripts/post-restore-prod-sync.mjs --env=.env
```

---

## 四、 阶段 3：切库上线 + 同步 OpenResty 与 Cloudflare

1. **推送代码到 Git 仓库**（先在本地提交验证无误的代码变更），在 VPS 上先修改 `.env` 中的 `DATABASE_URL` 末尾库名为 `fpgacenter_v2`（同时记下旧库名 `fpgacenter` 以便 10 秒回滚）。
2. **使用 `SKIP_DB=1` 构建部署**（因为新库结构与数据已经完整就绪，无需跑 `prisma db push`）：
   ```bash
   cd /opt/fpgacenter
   SKIP_DB=1 STOP_APP_BEFORE_BUILD=1 CLEAN_NEXT=1 HEALTH_URL=https://fpgacenter.com bash update.sh
   ```
3. **同步 OpenResty 网关配置（解除 `page >= 100` 强制 404）**：
   - 将仓库最新的 `ops/openresty/00-fpgacenter-guard.conf` 同步到服务器 OpenResty 配置目录；
   - 执行 `nginx -t && nginx -s reload`（或 `openresty -t && openresty -s reload`）。
4. **Cloudflare 边缘放行检索型 AI 爬虫**：
   - 登录 Cloudflare 控制台 → 选中 `fpgacenter.com` → **Security → Bots / AI Audit**：
     - 放行 `OAI-SearchBot`、`ChatGPT-User`、`PerplexityBot`、`Claude-SearchBot`（若只反训练爬虫，仅保留拦截纯训练 Bot 即可）。
5. **10 秒回滚预案**：
   - 如果上线后抽检发现任何异常，只需将 `.env` 里的 `DATABASE_URL` 改回旧库 `fpgacenter`，切回旧 commit 并 `pm2 restart fpgacenter`，老库原封不动，10 秒恢复。

---

## 五、 上线后 5 分钟必做验收

- 访问 `https://fpgacenter.com/sitemap.xml`：确认产品分片已从 108 片收敛为 10 片（约 `486,320` 条可索引产品），且 `sitemaps/static.xml` 包含 `/fpga/xc6slx9` 等 `912` 个根型号矩阵页（当前本地导出包 `output/fpgacenter_catalog_release.dump` 为 `102.94 MB`）；
- 访问 `https://fpgacenter.com/fpga/xc7a35t` 与 `https://fpgacenter.com/product/xilinx/XC7A35T-1CPG236C`：确认解码表、根型号矩阵、相邻兄弟型号内链及右侧页内快询框均正常展示；
- 访问 `https://fpgacenter.com/category/power-management?page=100`：确认返回 **HTTP 200** 而非 404；
- 访问 `https://fpgacenter.com/robots.txt`：确认 `Bingbot` 已无 `Crawl-delay: 5`，已加入 `Disallow: /rfq?*` 且放行检索型 AI Bot；
- 登录 **Bing Webmaster Tools**（免费，可直接从 GSC 一键导入站点）提交 `https://fpgacenter.com/sitemap.xml` 并开启 IndexNow 推送。
