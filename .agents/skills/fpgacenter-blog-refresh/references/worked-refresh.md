# 示范：一条“能否换料”查询，应该改哪一页？

**输入示例：** “供应商报的是 EP4CE22F17C6N，旧 BOM 写 EP4CE22F17C8N。想更新已有文章，也想接住搜这两个料号的人。”这是编辑演示，不是真实询盘，不代表目前缺少这段内容或两个型号有货。

| 读者实际要做什么 | 对应入口 | 编辑动作 |
|---|---|---|
| 决定换速度档前需复核什么 | [FPGA speed grades](https://fpgacenter.com/blog/fpga-speed-grades-explained) | 保留原 URL 和原有 Artix 算例；先在最新正文查完整 OPN 和原判断。如已有等价案例，仅修正仍过强的原句，或判定不改。 |
| 看懂 F17、C 和 6 在料号中各是哪一段 | [Altera 料号拆解文章](https://fpgacenter.com/blog/altera-intel-part-number-decoder) | 链到解释，不复制拆解全表。需要输入任意字符串则指向[站内解析工具](https://fpgacenter.com/tools/fpga-part-number-decoder)。 |
| 为一张旧 BOM 寻找 Cyclone 货源 | [Altera Cyclone 系列采购页](https://fpgacenter.com/fpga-sourcing/altera-cyclone) | 不把系列采购意图作为两篇博文的主词。 |
| 查指定料号价格/询货 | [EP4CE22F17C8N 型号页](https://fpgacenter.com/product/altera/EP4CE22F17C8N) | 使用前复核准确型号和 canonical。不另开一篇 “Buy EP4CE22F17C8N”。 |

**局部改稿，非完整 `content`。** 若旧文仍把换档一概描述为可直接替换，替换那条判断；如果已改正，就跳过。下面是复核原厂订货表两行之后才能使用的英文示例，不是审批结论：

> A matching pin count is not approval to substitute one speed grade for another. Altera’s [EP4CE22 F17 ordering table](https://www.altera.com/products/fpga/cyclone-iv/e/ep4ce22-f17) lists both EP4CE22F17C8N and EP4CE22F17C6N with 256 pins. Before accepting the quoted part, ask the board owner to check the exact device assignment and review setup and hold timing against the project’s constraints. If the archived project or timing report is missing, keep the offered part as a candidate, not an approved alternate.

**编辑底稿：** 原厂依据是该表中两个完整 OPN 各自的 `Pin Count` 单元格，不是家族页的概述。256 是对这两行的描述，不是所有 Cyclone IV 的脚数。时序复核是编辑建议，并非 FPGACenter 已重跑工程。无原板工程、批次报价或质检记录，不能写出可互换结论、性能提升百分比、库存或承诺交期。复用时重开原厂表并记录实际查阅日。

**证据不足时如何改：** 本次检查原厂页面时，网页文本视图只返回 “Loading Products”；旧搜索快照虽有两行料号，不能作为本次实时确认。若编辑也拿不到表行或官方 PDF，不引用 256 或宣称已核实。可先交这句不依赖脚数断言的英文改稿：“Do not approve the quoted part from the order code alone. Ask the board owner to verify the package and pinout for both ordering codes and check setup and hold timing in the archived project before releasing the BOM change.”

**本次案例的成功标准：** 读者知道哪项事实已被证实、哪项仍需工程签字，而不是看到更多型号。若目标是增加搜索点击，先留这张旧文的非品牌查询基线；若目标是询盘，再看从这张文章进入询价且提交完整型号的访问。两者不互相代替。
