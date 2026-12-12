# 渠道发现与筛选

从推广网站的实际业务推导渠道，不默认用户在推广软件。电子元器件供应商适合研究电子行业、工业供应商、企业名录和区域商会；软件产品另选产品目录。只有真实业务符合资格才提交，不把经销商伪称制造商或授权代理商。

来源顺序：用户名单和历史账本 → 相关行业的公开名录 → 搜索企业/行业 + add company、supplier directory、submit listing、供应商入驻 → 竞争对手公开企业资料页面。付费外链数据库并非必需；没有数据不要编造 DR、流量、成功率。

导入 CSV 只建候选队列，不表示允许提交。`platform_domain` 用于防重：同一平台的 www、主站、提交子域和托管表单明确归到一个平台；不能用“最后两个域名标签”猜注册域名。外部托管表单须验证它与平台的归属，再记录真实表单 URL 和平台身份。

逐站检查以下条件，输出 JSON 给 `review`：

```json
{
  "eligible": true,
  "checks": {
    "relevant": true,
    "real_audience": true,
    "eligible_business": true,
    "free_submission": true,
    "no_forced_reciprocal": true,
    "no_existing_listing": true,
    "automation_permitted": true
  },
  "reason": "说明业务匹配、现有条目搜索及费用检查结果",
  "evidence": "evidence/channel-review-001"
}
```

`automation_permitted` 表示经检查未发现禁止且入口允许正常提交，不是声称取得了平台特别许可。未知值用 false 并暂存候选；不要用 true 掩盖未检查。已有条目优先记录并核实，不能换一个路径/账号重发。支付或互链要求不属于默认免费流程，另行列出，用户没有选择时跳过。

没有适用的固定 DR 或每日提交量“安全阈值”。按站点限制及执行容量设置批次；初次可用 5 个相关候选验证工作流，这是操作选择，不是 SEO 保证。

拒绝低质量目录网络、伪造身份、无关评论群发。公开链接文字用真实品牌或网址，按平台要求自然介绍业务。文案可按受众和字数调整，所有事实保持一致。
