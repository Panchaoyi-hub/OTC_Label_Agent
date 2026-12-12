# 本体抽取和质检记录

| 核对项 | 原始依据 | 处理 |
| --- | --- | --- |
| Tylenol 500 mg 牙痛用途漏匹配 | 记录 53536dcd-8f52-e352-e063-6294a90aa943 的 `indications_and_usage` 中有 `toothach`。模型候选标为 toothache。 | 人工核对原文后允许该截断拼写，证据保留原字段。从 7 条牙痛标签修为 8 条。 |
| 模型对非发热用途的扩大 | Excedrin Migraine 的 `indications_and_usage` 只写 migraine，模型候选把它归入 headache。 | 当前按用途字段明确表示的 12 种症状收录。该映射未纳入本体。 |
| 模型跨条目误配 | Gas-X Extra Strength 的用途写的是与气体相关的症状。模型候选给出虫咬等皮肤语义。 | 不采纳，按原文保留标签。 |
| 剂型写得过粗 | Zyrtec 10 mg 和 Gas-X Extra Strength 的包装主展示栏明确标为 chewable tablets。Gold Bond 主展示栏是 lotion。 | 修正为咀嚼片和外用洗剂。 |
| 成分元数据与标签用语不完全一致 | Caladryl 的 Drug Facts 把其中一个成分列为 Calamine，而 `openfda.substance_name` 采用其他标法。 | 按 Drug Facts 建成分关系，保留元数据与成分原文供复核，不主动推导成分类同或药理等效。 |
| 同标签多个变体 | Cortizone 10 标签有多个包装和变体，主展示栏明确列出 Cooling Relief Gel。 | 只收录该明确变体，并保留共用条款的标签范围。仅输入家族名时要求用户确认。 |
| 确认运行分组 | D02 首轮增强组未匹配混合中英文字的 Tylenol 规格，D04 首轮基线模型超出输出上限。 | 增加两个已确认的产品别名，限制基线叙述并增加其输出上限，再用同四道开发题复测。 |

自动验证覆盖 40 条原始记录哈希、四类条目数量、12 个症状概念、产品命中与资料不足。对基准本体注入三种错误：串用另一个规格的记录、漏掉复方的一个成分、把先咨询条款并入不得使用类别。复测均能定位到预设问题。模型辅助提取结果及提示词保存在 `data/model_extraction_review.json`。

