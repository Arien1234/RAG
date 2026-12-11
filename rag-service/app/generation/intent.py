from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class QuestionIntent:
    kind: str
    label: str
    structure_hint: str


_RULES: list[tuple[str, str, str, tuple[str, ...]]] = [
    (
        "comparison",
        "对比分析",
        "常适合先短述再上表格，或分段对比；若差异很少，一段话即可。",
        ("对比", "比较", "区别", "差异", "优缺点", "vs", "versus", "哪个更", "还是"),
    ),
    (
        "howto",
        "操作指导",
        "常适合用 1. 2. 3. 有序列表写步骤，前后可加一两句说明；命令可放代码块。",
        ("如何操作", "怎么操作", "步骤", "怎么配置", "如何配置", "安装", "部署", "上手", "教程", "怎么用"),
    ),
    (
        "process",
        "实现流程",
        "可先用段落总述，再用 1. 2. 3. 列出关键环节；环节少时整段叙述也可以。",
        ("流程", "链路", "流水线", "pipeline", "入库", "问答流程", "处理过程", "先后", "顺序"),
    ),
    (
        "architecture",
        "系统架构",
        "可用自然段落写总体，必要时用小标题或简短列表/表格梳理模块职责；避免无意义的一行一个组件。",
        ("架构", "技术栈", "组成", "模块", "职责", "拓扑", "分层", "前后端", "系统怎么", "整体设计"),
    ),
    (
        "analysis",
        "技术分析",
        "多用连贯段落讲清因果；若要点很多，可辅以短列表，但不要为了列表而列表。",
        ("为什么", "原因", "原理", "机制", "作用", "影响", "如何工作", "怎么工作", "为何"),
    ),
    (
        "summary",
        "总结归纳",
        "可用段落提炼，或短列表列要点；自行判断哪种更清楚。",
        ("总结", "归纳", "概述", "概括", "要点", "综述"),
    ),
    (
        "concept",
        "概念解释",
        "通常一段或数段即可；除非要拆分多个并列义项，否则不必列表。",
        ("是什么", "什么是", "含义", "定义", "解释一下", "概念", "指的是"),
    ),
    (
        "fact",
        "简单事实",
        "直接短答，通常不用标题和列表。",
        ("多少", "哪个", "是否", "有没有", "叫什么", "版本", "端口", "地址"),
    ),
]


def detect_intent(question: str) -> QuestionIntent:
    text = (question or "").strip().lower()
    compact = re.sub(r"\s+", "", text)
    for kind, label, hint, keywords in _RULES:
        for key in keywords:
            needle = key.lower()
            if needle in text or needle in compact:
                return QuestionIntent(kind=kind, label=label, structure_hint=hint)
    if len(compact) <= 18 and ("?" in question or "？" in question or compact.endswith(("吗", "呢", "嘛"))):
        return QuestionIntent(
            kind="fact",
            label="简单事实",
            structure_hint="直接短答，通常不用标题和列表。",
        )
    if any(token in compact for token in ("怎么", "如何", "怎样")):
        return QuestionIntent(
            kind="howto",
            label="操作指导",
            structure_hint="常适合用 1. 2. 3. 有序列表写步骤，前后可加一两句说明；命令可放代码块。",
        )
    return QuestionIntent(
        kind="concept",
        label="概念解释",
        structure_hint="通常一段或数段即可；除非要拆分多个并列义项，否则不必列表。",
    )
