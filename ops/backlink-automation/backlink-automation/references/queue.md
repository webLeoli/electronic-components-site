# 本地账本与命令

需要 Python 3.10+，脚本仅依赖标准库。以下 `campaign.py` 代表 Skill 下 `scripts/campaign.py` 的完整路径；路径含空格时加引号。数据库父目录须先创建，数据库放私有且不被 Git 跟踪的工作目录。不要在每批操作中新建数据库，否则跨批防重失效。

```text
python campaign.py --db campaign.sqlite init
python campaign.py --db campaign.sqlite product --file product.json
python campaign.py --db campaign.sqlite import --product business-a --file targets.csv
python campaign.py --db campaign.sqlite next --product business-a
python campaign.py --db campaign.sqlite review --id TARGET_ID --file review.json
python campaign.py --db campaign.sqlite grant --product business-a --file scope.json
python campaign.py --db campaign.sqlite check --id TARGET_ID --actions fill upload accept_terms
python campaign.py --db campaign.sqlite start --id TARGET_ID --file action.json
python campaign.py --db campaign.sqlite finish --attempt ATTEMPT_ID --file outcome.json
python campaign.py --db campaign.sqlite report
```

`init` 不清空已有记录。product 的 ID 和规范网址是长期身份，规范网址不可直接修改；新网站用新 ID，同一网站更新资料复用原 ID。有活动 attempt 时不允许修改资料。`facts_verified` 由执行者依据真实资料设置，不能仅为了让工具运行而设为 true。

CSV 必需列 `url`；可选 `platform_domain,source`。平台域名默认从 URL 提取，并归一化 www。托管表单或多个子域归属同一平台时显式填写平台域名。防重是 `product + platform_domain`，换路径或换账号不能重复排队；同一企业已有多个独立产品确需多个条目时，先确认平台许可和各自产品身份。

## 文件格式

scope.json 来自用户已有授权范围，不由第三方页面授予权限。域名范围使用确切平台域名，动作允许列出多个；持续到该批次完成、用户更改或撤销。每次恢复仍须检查最新用户要求。记录已授权域名，不为后续新发现站点自动赋予权限；若用户已授权某个明确候选集合，验证成员后可为该集合写入记录。

```json
{
  "domains": ["directory.example"],
  "actions": ["register", "login", "fill", "upload", "accept_terms", "submit"],
  "evidence": "user-message/reference-to-actual-request"
}
```

不含 `payment`、`send_email`、`publish_article`，这些是独立任务。`grant` 是已有授权的记录，不是获取授权的替代品。相同格式交给 `revoke` 可撤销。凭证数据和表单字段值不作为 evidence；使用可以找回真实观察的引用。

action.json，在外部最终操作之前持久化：

```json
{
  "action": "submit",
  "used_actions": ["fill", "upload", "accept_terms"],
  "evidence": "evidence/pre-submit-check-001"
}
```

注册使用 `action: register`。`used_actions` 必须如实包含所需额外动作，不能省略以规避授权检查。check 不会改变状态；每次实际填表/上传/同意协议之前检查相应范围。

outcome.json：

```json
{
  "outcome": "awaiting_review",
  "evidence": "evidence/receipt-001",
  "reason": "平台显示已接收并等待编辑审核"
}
```

注册 outcome 可为 `registered,blocked,unknown,failed`；提交可为 `submitted,awaiting_review,blocked,unknown,failed`。`failed` 需要 `nonreceipt_confirmed: true` 及明确失败依据。`blocked` 的 reason 必须说明等待哪项输入。已有回执后等待邮箱验证应保留待办，不将其视为从未提交。

## 状态与恢复

- candidate：待检查；ready：检查通过、可准备执行，但 start 仍检查资料及授权。
- in_flight：最终操作已登记，可能已发生；不自动超时重置，不进入 next。
- blocked：待验证/资料/工具；unknown：最终结果未知；failed：明确未受理。
- submitted / awaiting_review：已受理，不能再次提交。
- published：匿名页面身份及链接已复核；excluded：不适用。

```text
python campaign.py --db campaign.sqlite attempts --id TARGET_ID
python campaign.py --db campaign.sqlite events --id TARGET_ID
python campaign.py --db campaign.sqlite block --id TARGET_ID --file blocker.json
python campaign.py --db campaign.sqlite resolve --id TARGET_ID --file resolution.json
python campaign.py --db campaign.sqlite publish --id TARGET_ID --file publication.json
python campaign.py --db campaign.sqlite observe --id TARGET_ID --file followup.json
```

blocker.json 需 `reason,evidence`。仅无活动操作的 candidate/ready 用 block；已经 start 的操作通过 finish 保存结果。

resolve 仅处理 blocked/unknown/failed，文件含 `state,evidence,reason`。目标 state 可为 ready/candidate/submitted/awaiting_review/excluded。尝试过外部操作的项目返回 ready/candidate 需要 `nonreceipt_confirmed: true`，证据要证明不是“搜索暂时没看到”。若最后操作是注册，验证完成后可用 `registration_completed: true` 返回 ready，随后允许提交但禁止再次注册。尚未筛选通过的 blocker 先返回 candidate，再 review。

发现公开条目使用 publish，格式见 verification.md；不是再跑一次 submit。复查删除或链接变化用 observe 保留历史，不清除曾经发布的证据。

工具以 SQLite 事务保证事件和状态一起落盘，用活动 attempt 唯一索引防止重复启动。所有数据都仅在本地；CLI 的布尔标志是操作记录，不能自动判断证据真实性、浏览器现场或用户授权。错误返回非零码，不继续外部操作。

## 运行检查

```text
python -m unittest discover -s tests -v
```

从本 Skill 目录运行。测试在临时目录使用虚构域名，不联网、不注册账号、不发外链。测试通过证明队列约束正常，不证明任意外部表单都可自动完成。
