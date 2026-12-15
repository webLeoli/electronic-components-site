# 内容通道试跑:/fpga/5ceba5

2026-12-15。把第二阶段"内容通道"对着一个真实页面从头走了一遍,产出一段可上线的英文内容(`content.md`),目的是检验流程,不是上线。没有改动网站的任何文件。

## 每一步由谁做

| 步骤 | 由谁 | 文件 |
| --- | --- | --- |
| 选页面 | 规则(第一阶段检测器的结果) | — |
| 找到官方文档里相关的表和图 | AI | — |
| 从表里取数 | 规则:按行名和表头定位,保留原文行;同一件事有两处出处的必须一致 | `extract_facts.py` → `facts.json` |
| 读图(迁移路径图,文字层里没有底色) | AI,标记为"需人确认" | `manual_facts.json` |
| 写文字 | AI,只写带占位符的句子,每句标明依据的事实 | `content.tmpl.md` |
| 填数、生成表格 | 规则 | `render.py` → `content.md`、`content.html`、`ledger.json` |
| 核对 | 规则 | `validate.py` |
| 审稿 | AI(与起草不同的模型),只能否决 | `review/` |
| 批准上线 | 人 | 未做 |

正文里的数字、型号、引文没有一个是 AI 手打的。

## 复现

官方文档不随仓库保存,按 `sources.json` 里的地址下载后用 `pdftotext -layout` 转成文本,校验值见同一文件。

```bash
python3 -I extract_facts.py <overview.txt> <handbook.txt> <live_page.html> facts.json
```

```bash
python3 render.py .
```

```bash
python3 validate.py . <overview.txt> <handbook.txt> <live_page.html>
```

```bash
python3 test_mutations.py <overview.txt> <handbook.txt> <live_page.html>
```

把这块内容放到兄弟页会怎样(在 `seo-agent` 目录下,用它的虚拟环境):

```bash
.venv/bin/python trial/5ceba5/simulate_rollout.py <live_5ceba5.html> <live_5ceba7.html>
```

## 结果

- 规则取出 55 条事实,18 项交叉核对全部一致。
- 正文 38 句:26 句直接对应出处,5 句是推论,7 句是建议。
- `test_mutations.py` 故意制造 12 种错误,规则全部拦下;另有 2 种规则拦不住(两个占位符放反、一句不带数字的无依据断言),靠审稿拦。
- 审稿三次:真稿通过(核对 78 项,1 处措辞问题);埋了 5 处错误的稿被否决,5 处全部指出;修改后的终稿通过(核对 104 项,0 处错误)。终稿之后又按审稿意见加了两句,这两句只经过规则核对。
- 模拟把整块内容放到兄弟页 `/fpga/5ceba7`,用第一阶段的近重复算法比较两个整页:今天 0.39;原样照搬 0.875;只换型号代码 0.721;句子相同、数字全不同 0.373。检测的阈值是 0.8,后两种都不会报。兄弟页的内容是改写出来的,不是用它自己的事实渲染的。

## 还没有做到的

- 起草和审稿用的都是 Anthropic 的模型,没有接 DeepSeek 和 OpenAI;设计要求审稿与起草来自不同厂商。
- 两份官方文档取自公开镜像,其中器件概览是 2015 年的版本;厂商官网在测试环境里访问不到,没有和最新版核对。
- 迁移路径图是 AI 读图得到的,5 句推论也没有出处原文,上线前需要懂器件的人确认。
- 内容对搜索表现的影响没有验证,也无法靠这一页验证。
- 模板只为这一个型号渲染过,没有套到同系列的其他型号上。

## 对设计的影响

试跑暴露了原设计的五处问题,已经写回 `docs/phase2-design.md`(§3.1 和 §12)和 `docs/phase2-flow.md`(第 3 版,图 9、10、11)。
