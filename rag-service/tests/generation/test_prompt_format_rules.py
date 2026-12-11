from app.generation.intent import detect_intent
from app.generation.prompt import SYSTEM_PROMPT, build_messages


def test_system_prompt_lets_model_choose_format():
    assert "自主决定" in SYSTEM_PROMPT or "自行选择" in SYSTEM_PROMPT
    assert "有序列表" in SYSTEM_PROMPT or "1. 2. 3." in SYSTEM_PROMPT
    assert "表格" in SYSTEM_PROMPT
    assert "固定" in SYSTEM_PROMPT and "模板" in SYSTEM_PROMPT
    # Both extremes discouraged
    assert "清单" in SYSTEM_PROMPT or "列表" in SYSTEM_PROMPT
    assert "加粗" in SYSTEM_PROMPT or "**" in SYSTEM_PROMPT


def test_user_prompt_asks_for_autonomous_layout():
    sources = [
        {
            "document_id": "d1",
            "source_name": "arch.md",
            "section": "架构",
            "content": "前端采用 Vue 3，业务后端使用 NestJS，RAG 服务由 FastAPI 构建。",
            "score": 0.9,
        }
    ]
    messages = build_messages("介绍系统架构", [], sources)
    assert isinstance(messages, list)
    user = messages[-1]["content"]
    assert "自行决定" in user or "由你根据内容自行决定" in user
    assert "1.2.3" in user or "1/2/3" in user or "有序" in user
    assert "表格" in user
    assert "写作硬性要求：\n-" not in user


def test_howto_intent_suggests_numbered_steps_but_architecture_is_flexible():
    howto = detect_intent("如何安装并启动项目？").structure_hint
    assert "1." in howto or "有序" in howto or "步骤" in howto
    arch = detect_intent("请介绍系统整体架构与技术栈").structure_hint
    assert "段落" in arch or "列表" in arch or "表格" in arch
