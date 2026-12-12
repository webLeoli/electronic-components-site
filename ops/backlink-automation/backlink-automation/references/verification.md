# 成果核实

可靠服务端回执或账号后台记录 → submitted；明确进入编辑审核 → awaiting_review。点击、跳转、表单清空、按钮变灰和泛化 thank-you 页面不独立证明提交成功。

确认公开条目时：

1. 在无需登录的公开页面复查，排除预览页、账号后台和仅自己可见的资料；确认平台与所推广企业身份正确。
2. 阅读渲染页面或 HTML 中真正的 `<a href>`，解析相对 URL 和 `<base>`。记录实际 href 及 rel；不在 HTTP 响应头中寻找 HTML rel 属性。
3. 精确核对规范目标 URL，不能用字符串包含或域名后缀宽松匹配。重定向链接须检查最终目的地；无法确认则记未验证。主页链接到特定落地页或 www 别名需要先确认真实等价性，不能自动放宽。
4. 记录 nofollow、ugc、sponsored，页面 robots/X-Robots-Tag，以及检测时间。未发现 nofollow 不等于保证搜索权重；未发现 noindex 不等于已被收录。

`scripts/inspect_link.py --html captured.html --page-url https://directory.example/company/brand --target https://brand.example/` 对已有 HTML 做离线精确链接检查，输出链接和 rel、meta robots、HTML 哈希。它不会请求网络，不能证明匿名可见、实际渲染可见、重定向或搜索收录。脚本发现隐藏/脚本/模板链接不应作为公开成果；浏览器复核仍是 `publish` 的前提。

`publish` 接收经过执行者核实的 JSON：

```json
{
  "public_url": "https://directory.example/company/brand",
  "link_url": "https://brand.example/",
  "anonymous_access": true,
  "identity_matches": true,
  "visible_link": true,
  "rel": ["nofollow"],
  "robots": [],
  "evidence": "evidence/public-listing-001"
}
```

这些布尔值是证据摘要，脚本不能代替浏览器验证其真实性。证据至少指向本次观察或截图；未知、已提交或候选中发现的现有链接也可直接核实为 published，不必为走流程重新提交。外部托管的公开页面可与平台不同域名，但必须确认归属。

已发布页面消失时，不重新发外链。保留原 published 记录，追加本次复查 `observe` 事件及失效原因，调查删除、跳转或审核变化。若用户要求持续监控，通过宿主自动化单独配置，非后台脚本假装持续运行。
