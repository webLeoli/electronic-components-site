# 上游研究与融合决策

核查日期：2026-09-22。链接指向公开上游，内容可能更新；本实现独立编写，未复制上游代码和目录数据库。以下判断针对实际读到的文件，不代表完整安全审计或成功率测试。

- [flaqai/backlink_skills](https://github.com/flaqai/backlink_skills)：阅读 V1/V2 workflow、browser-control-routing。吸收两阶段筛选、验证队列、结果证据和恢复；将小批质量检查与大批队列合并。授权遵从当前用户范围，不沿用每个按钮重新请求的交互。防重收紧到同一个推广网站和平台，避免账号/表单路径改变导致重复创建。
- [backlink-pilot submit.js](https://github.com/s87343472/backlink-pilot/blob/main/src/submit.js)、[generic.js](https://github.com/s87343472/backlink-pilot/blob/main/src/sites/generic.js)、[tracker.js](https://github.com/s87343472/backlink-pilot/blob/main/src/tracker.js)：吸收平台适配器和统一调度思路。读到的 generic 在没有提交按钮时也会返回，dispatcher 却将返回视为 submitted；新实现要求回执。YAML 追加历史换为 SQLite 原子状态及事件；不纳入博客评论群发和验证码绕过功能。
- [ai-directories submit_directories.py](https://github.com/man0l/ai-directories/blob/main/submit_directories.py)：吸收字段检查、渠道导入和进度追踪。读到的代码会填固定日期、默认 Founder，点击先于文件上传，且以点击标志判断 submitted；全部改为真实资料映射、上传先行和服务端结果判断。当前脚本已从环境变量取凭据，和旧 README 的明文配置描述存在差异，因此不重复将旧 README 当成当前代码事实。
- [backlink-claude-skill SKILL.md](https://github.com/whatsuppiyush/backlink-claude-skill/blob/main/SKILL.md)：吸收相关性匹配、竞争对手公开线索和去重。其定位是寻找/计划，不是填表；不引入付费服务营销提示，不把 340+ 清单当成所有行业都适用。
- [marketingskills directory-submissions](https://github.com/coreyhaines31/marketingskills/blob/main/skills/directory-submissions/SKILL.md)：吸收按渠道适配文案及跟踪字段。舍弃软件行业限定的硬性启动清单和未验证增长目标。其用响应头检查 HTML rel 的办法不可用，改为真实 DOM/HTML 链接检查。
- [DomainRank domainrank-submit](https://github.com/DomainRank/ai-seo-skills/blob/main/skills/domainrank-submit/SKILL.md)：吸收正式 API 优先和 409 重复处理。文档显示 basic 也消耗 credits，不能把开源 Skill 等同于免费提交服务；未内置未经现场验证的调用。

不合并成“复制所有提示词”：流程决策在 Skill，平台细节在 adapter，真实业务在独立 profile，执行证据在本地账本。浏览器工具和网站验证依赖现场能力，安装完成不等于目标站点已实测。
