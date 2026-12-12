# 非处方药标签查询助手

在终端用中文查 40 份美国非处方药标签，可以查用途、成分和警示，也可以查看回答引用的原文。

## 怎么用

1. 完整解压项目包。电脑需要 Python 3.10 或更新版本，无需安装额外的 Python 包。
2. 连接北邮校园网或学校 VPN，将自己的北邮「人人有算力」API Key 存入 Windows 用户变量 `BUPT_API_KEY`。
![alt text](image.png)
3. 双击 **打开药品助手.cmd**。看到输入提示后直接打中文，例如「哪些入库标签明确写了流鼻涕？」输入 `/来源` 看上一答的出处，`/新对话` 清空前文，`/退出` 关闭助手。

默认使用 DeepSeek V4 Flash。要临时切到 Qwen，照首页的 PowerShell 命令操作即可（可能随「人人有算力」平台模型变更而需要改动）。

## `data/` 存的是资料

| 文件 | 打开能看到什么 |
| --- | --- |
| `raw/` | 40 份原始标签 JSON，即从 openFDA 下载的【原始资料】。 |
| `manifest.json` | 标签目录。按产品找到原始文件、下载链接和版本，也可以用文件校验值确认资料有没有变。 |
| `ontology.json` | 项目的【本体】。把商品规格、成分、症状和标签原文连起来。正常使用查询助手和对照实验 B 组会把这份文件一并发给模型。 |
| `quality_notes.md`、`review.json` | 前者记录整理时发现和修正了哪些问题，后者按产品保存成分核对的原文依据。 |
| `model_extraction_review.json` | 早期请模型帮忙提取成分、症状等信息时留下的提示词和候选结果。 |

## `evaluation/` 存的是实验材料

| 文件 | 打开能看到什么 |
| --- | --- |
| `dev_questions.json`、`test_questions.json` | 12 道【开发题】和 40 道正式【实验题】。队友写正式标准答案时看后者。 |
| `formal_chat_v3_review.md`、`formal_chat_v3.jsonl` | 40 道【实验题】在【A、B两组】对照实验下的【实测输出】。前者把每题的两组答复放在一起，方便阅读，后者保存 80 份答复的原始记录。 |
| `scoring_guide.md` | 【人工判分规则】，例如怎样判断规格是否答对、出处是否支持正文。 |
| `test_key_spec.json`、`test_answer_key_draft.json` | AI 辅助拟定的逐题规则，以及程序按这些规则补齐出处后生成的【AI参考答案】。 |
| `formal_chat_v3_summary.json` | 程序算出的状态一致性、引用覆盖和 Token 用量。人工评分另做。 |
| `chat_demo_v3_final.txt` | 以前运行助手的终端记录，可以看到追问和 `/来源` 的效果。 |

**队友判分顺序**　先用 `test_questions.json` 和 `data/raw/` 独立写答案，再按 `scoring_guide.md` 核对两组答复。A 组收到题目和标签，B 组额外收到本体。
