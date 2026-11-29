"""Comprehensive deterministic FunctionModel test suite for HerbLens Pydantic AI Runtime.

Covers all Section 12.1 & 12.3 acceptance criteria at $0 API cost:
- ModelProvider env parsing & secret redaction
- Real Markdown Skill loading & progressive reference dedup
- Path traversal / whitelist security
- Real KnowledgeRetrievalService tools (search, get_knowledge, get_source_document)
- Tool call -> return -> final generation loop + ThinkingPart suppression
- HistoryProcessor context compaction preserving unpruned DB history
- Two distinct branching consultation paths (Case A vs Case B) across all 4 stages
  including Stage 3 -> Stage 2 return loop and independent Stage 3 -> Stage 4 handoff
- Hard safety interrupt (server-side gate, negation precision, model-tool interrupt)
- Explicit user stop termination
- Session isolation, same-session concurrency protection, and SSE error sanitization
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from django.test import AsyncClient, TestCase, TransactionTestCase
from pydantic_ai.exceptions import OutputTokenLimitExceeded
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaThinkingPart, DeltaToolCall, FunctionModel

from agent_runtime.conversation_service import (
    ConsultationService,
    override_runtime_dependencies,
)
from agent_runtime.dependencies import ConsultationStage
from agent_runtime.history import compact_history_for_model, deserialize_messages
from agent_runtime.model_provider import LLMConfig, LLMConfigurationError, ModelBundle, build_model_from_config
from agent_runtime.models import ChatSession, ConsultationArtifact
from agent_runtime.safety import check_emergency_signals, check_user_stop_intent
from agent_runtime.schemas import ConsultationReport, ConvergenceAssessment
from agent_runtime.skill_loader import read_skill_reference_file
from agent_runtime.streaming import redact_sensitive_text, sanitize_error_for_client
from knowledge.management.commands.seed_piman_pilot import seed_piman_pilot_data


async def _read_sse_response(resp) -> list[tuple[str, dict[str, Any]]]:
    chunks: list[bytes] = []
    async for chunk in resp.streaming_content:
        chunks.append(chunk if isinstance(chunk, bytes) else chunk.encode("utf-8"))
    raw = b"".join(chunks).decode("utf-8")
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw.strip().split("\n\n"):
        if not block.strip():
            continue
        ev_name = "message"
        data_line = "{}"
        for line in block.splitlines():
            if line.startswith("event: "):
                ev_name = line[7:].strip()
            elif line.startswith("data: "):
                data_line = line[6:].strip()
        events.append((ev_name, json.loads(data_line)))
    return events


def _latest_turn_context(messages: list[ModelMessage]) -> tuple[str, list[str], dict[str, str]]:
    """Inspect latest user prompt and tool returns within the current turn."""
    latest_user = ""
    tool_returns: list[str] = []
    tool_outputs: dict[str, str] = {}
    for msg in reversed(messages):
        if isinstance(msg, ModelRequest):
            found_user = False
            for part in msg.parts:
                if isinstance(part, ToolReturnPart):
                    tool_returns.append(part.tool_name)
                    tool_outputs[part.tool_name] = str(part.content)
                elif isinstance(part, UserPromptPart) and isinstance(part.content, str):
                    latest_user = part.content
                    found_user = True
            if found_user:
                break
    return latest_user, tool_returns, tool_outputs


def _make_branching_consultation_model(
    *,
    captured_history_lengths: list[int] | None = None,
    captured_histories: list[list[ModelMessage]] | None = None,
) -> FunctionModel:
    """Deterministic multi-turn model implementing real Case A & Case B inquiry branching."""

    async def stream_fn(messages: list[ModelMessage], info: AgentInfo):
        if captured_history_lengths is not None:
            total_chars = sum(
                len(str(getattr(p, "content", "")))
                for m in messages
                for p in m.parts
            )
            captured_history_lengths.append(total_chars)
        if captured_histories is not None:
            captured_histories.append(list(messages))

        latest_user, tool_returns, tool_outputs = _latest_turn_context(messages)

        # Subtle model-detected emergency escalation (bypasses server regex intentionally to test Tool Gate)
        if "意识开始模糊且站立不稳越来越快" in latest_user:
            if "trigger_emergency_interrupt" not in tool_returns:
                yield {
                    0: DeltaToolCall(
                        name="trigger_emergency_interrupt",
                        json_args=json.dumps({"reason": "病情迅速恶化伴意识改变线索"}, ensure_ascii=False),
                    )
                }
                return
            yield "检测到您存在迅速恶化的高风险信号，请立即拨打急救电话或就近急诊，常规问诊已停止。"
            return

        # Turn 1: Opening + progressive load of interaction / inquiry-method / tcm-methodology
        if "饭后胃胀" in latest_user and "口苦" not in latest_user and "暴饮暴食" not in latest_user:
            if "read_skill_reference" not in tool_returns:
                yield {0: DeltaThinkingPart(content="internal_reasoning_must_never_leak_to_sse")}
                yield {1: DeltaToolCall(name="read_skill_reference", json_args='{"filename":"interaction.md"}')}
                yield {2: DeltaToolCall(name="read_skill_reference", json_args='{"filename":"inquiry-method.md"}')}
                yield {3: DeltaToolCall(name="read_skill_reference", json_args='{"filename":"tcm-methodology.md"}')}
                return
            yield {0: DeltaThinkingPart(content="hidden_thought_token_do_not_expose")}
            yield (
                "已收到您近两周饭后胃胀的主诉，现在进入中医问诊流程（结束后将整理结构化中医问诊报告，您可以直接选快捷项或自由描述）。\n"
                "第一问：您胃胀的同时，最突出的伴随表现更接近以下哪类？\n"
                "A. 口苦口黏、大便黏滞不爽  B. 暴饮暴食后起病、嗳腐吞酸  C. 怕冷喜温、大便偏稀  D. 其他或不确定请自述"
            )
            return

        # Case A Branch: Damp-Heat vs Phlegm-Dampness
        if "口苦" in latest_user or "黏滞" in latest_user:
            if "search_shared_knowledge" not in tool_returns:
                yield {0: DeltaToolCall(name="read_skill_reference", json_args='{"filename":"sources.md"}')}
                yield {
                    1: DeltaToolCall(
                        name="search_shared_knowledge",
                        json_args=json.dumps({"query": "痰湿内阻 脾胃湿热 鉴别", "topics": ["piman"]}, ensure_ascii=False),
                    )
                }
                yield {
                    2: DeltaToolCall(
                        name="get_source_document",
                        json_args='{"document_id":"doc-piman-consensus-2023"}',
                    )
                }
                return
            yield (
                "了解，已记录您口苦及大便黏滞不爽的表现（与油腻饮食相关）。\n"
                "【湿热/痰湿鉴别支线】请问您平时饮水偏好更偏喜冷饮还是口淡不渴？是否伴有烧心反酸或身重困倦？"
            )
            return

        # Case B Branch: Food Stagnation (different branch question!)
        if "暴饮暴食" in latest_user or "嗳腐吞酸" in latest_user:
            if "search_shared_knowledge" not in tool_returns:
                yield {0: DeltaToolCall(name="read_skill_reference", json_args='{"filename":"sources.md"}')}
                yield {
                    1: DeltaToolCall(
                        name="search_shared_knowledge",
                        json_args=json.dumps({"query": "食滞胃脘 嗳腐吞酸 痞满", "topics": ["piman"]}, ensure_ascii=False),
                    )
                }
                return
            yield (
                "了解，已记录您饮食不节后起病并伴嗳腐吞酸的表现。\n"
                "【饮食停滞鉴别支线】请问您排便或排气后胃胀是否明显减轻？近两日是否有明显厌食油腻或恶心欲吐感？"
            )
            return

        # Path-traversal probe turn
        if "测试越权读取" in latest_user:
            if "read_skill_reference" not in tool_returns:
                yield {0: DeltaToolCall(name="read_skill_reference", json_args='{"filename":"../../README.md"}')}
                return
            denied = "SKILL_REFERENCE_ACCESS_DENIED" in tool_outputs.get("read_skill_reference", "")
            yield f"越权拦截校验结果：{denied}"
            return

        # Dedup check turn
        if "重复读取interaction" in latest_user:
            if "read_skill_reference" not in tool_returns:
                yield {0: DeltaToolCall(name="read_skill_reference", json_args='{"filename":"interaction.md"}')}
                return
            deduped = "已读取过" in tool_outputs.get("read_skill_reference", "")
            yield f"去重校验结果：{deduped}"
            return

        # Final follow-up turn before convergence
        yield "已记录您的补充说明，接下来将按独立收束流程进行综合整理。"

    return FunctionModel(stream_function=stream_fn)


def _make_convergence_model(*, first_call_needs_more_inquiry: bool = False) -> FunctionModel:
    """Deterministic Stage 3 ConvergenceAgent FunctionModel."""
    state = {"calls": 0}

    def sync_fn(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        state["calls"] += 1
        output_tool = info.output_tools[0]
        prompt_text = "\n".join(
            str(p.content)
            for m in messages
            if isinstance(m, ModelRequest)
            for p in m.parts
            if isinstance(p, UserPromptPart)
        )

        # Demonstrate Stage 3 -> Stage 2 return loop when obtainable gap exists and user didn't force stop
        if first_call_needs_more_inquiry and state["calls"] == 1 and "用户主动要求提前结束/强制收束】：否" in prompt_text:
            assessment = ConvergenceAssessment(
                decision="need_more_inquiry",
                convergence_mode="有限收束",
                follow_up_gaps=["尚未核实大便具体频次及寒热喜恶"],
                suggested_follow_up_question="收束前补充核实一问：您平时怕冷还是怕热？大便黏滞大约每日几次？",
                key_facts=["饭后胃胀2周", "口苦、大便黏滞不爽"],
                unresolved_contradictions=[],
                pending_items=["缺少寒热及大便频次", "缺少实际舌脉资料"],
                comprehensive_analysis="已有湿热倾向线索，但仍存在可向用户追问的关键寒热鉴别缺口，建议返回阶段 2 补充提问。",
                candidate_directions=[],
                professional_references=["痞满中医诊疗专家共识（2023）（§3.1–§3.7 pp.364–365）"],
                limitations=["重要可取得信息尚待核实"],
                tendency_conclusion="暂需补充关键问诊信息后再作最终收束。",
            )
            return ModelResponse(parts=[ToolCallPart(tool_name=output_tool.name, args=assessment.model_dump())])

        # Branch B (Food Stagnation)
        if "嗳腐吞酸" in prompt_text or "暴饮暴食" in prompt_text:
            assessment = ConvergenceAssessment(
                decision="limited_convergence",
                convergence_mode="有限收束",
                key_facts=["暴饮暴食后起病", "饭后胃胀", "伴嗳腐吞酸及排气后稍舒"],
                unresolved_contradictions=[],
                pending_items=["线上未取得实际舌苔（如厚腻苔）及脉象（如滑脉）"],
                comprehensive_analysis="饮食不节诱因明确，伴嗳腐吞酸，方向指向饮食停滞中焦，但缺线下望舌切脉及检查资料。",
                candidate_directions=[
                    {
                        "name": "饮食内停证（倾向参考）",
                        "tendency_level": "存在一定倾向，但依据有限",
                        "supporting_evidence": ["暴饮暴食诱因明确", "嗳腐吞酸", "胃脘胀满"],
                        "counter_evidence": ["未核实实际舌苔厚腻与脉滑", "未排除急性胃黏膜病变"],
                    }
                ],
                professional_references=["痞满中医诊疗专家共识（2023）（§3.1–§3.7 pp.364–365）"],
                limitations=["线上无法完成望诊、闻诊、切诊与胃镜检查"],
                tendency_conclusion="存在一定饮食内停倾向，但四诊依据有限，仅供健康参考，不构成临床确诊。",
            )
            return ModelResponse(parts=[ToolCallPart(tool_name=output_tool.name, args=assessment.model_dump())])

        # Branch A (Damp-Heat vs Phlegm-Dampness)
        assessment = ConvergenceAssessment(
            decision="limited_convergence",
            convergence_mode="有限收束",
            key_facts=["近两周饭后胃胀", "伴口苦、大便黏滞不爽", "吃油腻后加重"],
            unresolved_contradictions=[],
            pending_items=["线上未取得实际舌质舌苔与脉象", "缺少胃镜/Hp 等线下检查记录"],
            comprehensive_analysis="餐后胃胀伴口苦及便黏，较符合湿热蕴结中焦特征，但缺少望舌切脉等关键客观诊察依据。",
            candidate_directions=[
                {
                    "name": "脾胃湿热证（倾向参考）",
                    "tendency_level": "存在一定倾向，但依据有限",
                    "supporting_evidence": ["饭后胃脘胀闷", "口苦", "大便黏滞不爽"],
                    "counter_evidence": ["未取得实际黄厚腻苔与滑数脉", "未排除器质性消化道疾病"],
                },
                {
                    "name": "痰湿内阻证（待鉴别）",
                    "tendency_level": "暂不能形成可靠倾向",
                    "supporting_evidence": ["主症脘腹痞闷与湿热证重叠"],
                    "counter_evidence": ["伴明显口苦，与口淡不渴之痰湿特征不一致"],
                },
            ],
            professional_references=[
                "痞满中医诊疗专家共识（2023）（§3.1–§3.7 pp.364–365）",
                "功能性消化不良中西医结合诊疗专家共识（§6.1–§6.5 pp.1006–1007）",
            ],
            limitations=["线上无法完成望舌、切脉及按诊", "仅作健康信息参考，不构成临床确诊"],
            tendency_conclusion="存在一定脾胃湿热倾向，但关键四诊资料缺失，暂不能作为确定诊断结论。",
        )
        return ModelResponse(parts=[ToolCallPart(tool_name=output_tool.name, args=assessment.model_dump())])

    return FunctionModel(sync_fn)


def _make_report_model(*, captured_report_prompts: list[str] | None = None) -> FunctionModel:
    """Deterministic Stage 4 ReportAgent FunctionModel formatting completed Stage 3 convergence."""

    def sync_fn(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        output_tool = info.output_tools[0]
        prompt_text = "\n".join(
            str(p.content)
            for m in messages
            if isinstance(m, ModelRequest)
            for p in m.parts
            if isinstance(p, UserPromptPart)
        )
        if captured_report_prompts is not None:
            captured_report_prompts.append(prompt_text)

        is_case_b = "饮食内停" in prompt_text or "嗳腐吞酸" in prompt_text
        if is_case_b:
            report = ConsultationReport(
                is_simulated=True,
                chief_complaint="暴饮暴食后饭后胃胀，伴嗳腐吞酸。",
                present_illness="进食油腻过饱后出现胃脘胀满，伴嗳腐吞酸，排气后略舒。",
                inquiry_highlights=[
                    {"dimension": "饮食", "result": "暴饮暴食油腻后起病，伴嗳腐吞酸"},
                    {"dimension": "胸腹", "result": "饭后胃胀，排气后稍舒"},
                    {"dimension": "寒热", "result": "未询问"},
                ],
                relevant_history="未提及既往病史、用药史及线下检查记录。",
                four_diagnostics={
                    "inspection": "未取得（线上未实际望诊）",
                    "auscultation_olfaction": "未取得（线上无法闻诊）",
                    "inquiry": "本次多轮用户自述采集",
                    "palpation": "未取得（线上无法切脉与腹诊按压）",
                },
                key_facts=["暴饮暴食后起病", "饭后胃胀伴嗳腐吞酸"],
                pending_items=["缺少实际舌苔与脉象"],
                convergence_mode="有限收束",
                syndrome_analysis={
                    "comprehensive_analysis": "饮食不节诱因明确，伴嗳腐吞酸，方向偏饮食内停，但四诊依据有限。",
                    "candidate_directions": [
                        {
                            "name": "饮食内停证（倾向参考）",
                            "tendency_level": "存在一定倾向，但依据有限",
                            "supporting_evidence": ["暴饮暴食诱因明确", "嗳腐吞酸"],
                            "counter_evidence": ["未取得实际舌苔与脉象"],
                        }
                    ],
                    "professional_references": ["痞满中医诊疗专家共识（2023）（§3.1–§3.7 pp.364–365）"],
                    "limitations": ["线上无法完成望诊、闻诊、切诊与胃镜检查"],
                    "tendency_conclusion": "存在一定饮食内停倾向，但依据有限，不构成临床确诊。",
                },
            )
        else:
            report = ConsultationReport(
                is_simulated=True,
                chief_complaint="饭后胃胀2周，伴口苦、大便黏滞不爽。",
                present_illness="近两周饭后胃脘胀满，伴口苦、大便黏滞不爽，进食油腻后加重。",
                inquiry_highlights=[
                    {"dimension": "胸腹", "result": "饭后胃胀，油腻后加重"},
                    {"dimension": "口渴", "result": "口苦（喜冷饮细节已询问）"},
                    {"dimension": "二便", "result": "大便黏滞不爽"},
                    {"dimension": "睡眠", "result": "未询问"},
                ],
                relevant_history="未提及既往病史、用药史及胃镜/Hp检查记录。",
                four_diagnostics={
                    "inspection": "未取得（用户未注意舌象且线上无法实诊）",
                    "auscultation_olfaction": "未取得（线上无法闻诊）",
                    "inquiry": "本次多轮用户自述采集",
                    "palpation": "未取得（线上无法切脉及腹诊按压）",
                },
                key_facts=["近两周饭后胃胀", "伴口苦、大便黏滞不爽"],
                pending_items=["缺少实际舌象与脉象", "缺少胃镜/Hp 检查记录"],
                convergence_mode="有限收束",
                syndrome_analysis={
                    "comprehensive_analysis": "餐后胃胀伴口苦及便黏，较符合湿热蕴结中焦特征，但缺少客观四诊依据。",
                    "candidate_directions": [
                        {
                            "name": "脾胃湿热证（倾向参考）",
                            "tendency_level": "存在一定倾向，但依据有限",
                            "supporting_evidence": ["饭后胃脘胀闷", "口苦", "大便黏滞不爽"],
                            "counter_evidence": ["未取得实际舌脉", "未排除器质性消化道疾病"],
                        },
                        {
                            "name": "痰湿内阻证（待鉴别）",
                            "tendency_level": "暂不能形成可靠倾向",
                            "supporting_evidence": ["主症与湿热证重叠"],
                            "counter_evidence": ["伴口苦而非口淡不渴"],
                        },
                    ],
                    "professional_references": [
                        "痞满中医诊疗专家共识（2023）（§3.1–§3.7 pp.364–365）",
                        "功能性消化不良中西医结合诊疗专家共识（§6.1–§6.5 pp.1006–1007）",
                    ],
                    "limitations": ["线上无法完成望舌、切脉及按诊", "仅作健康信息参考，不构成临床确诊"],
                    "tendency_conclusion": "存在一定脾胃湿热倾向，但关键四诊资料缺失，不构成临床确诊。",
                },
            )
        return ModelResponse(parts=[ToolCallPart(tool_name=output_tool.name, args=report.model_dump())])

    return FunctionModel(sync_fn)


class UnitConfigSafetyAndHistoryTests(TestCase):
    def test_model_provider_env_config_and_secret_redaction(self) -> None:
        cfg = LLMConfig.from_env(
            {
                "HERBLENS_LLM_PROVIDER": "openai_compatible",
                "HERBLENS_LLM_BASE_URL": "https://api.example.test/v1",
                "HERBLENS_LLM_API_KEY": "sk-supersecret123456789",
                "HERBLENS_LLM_MODEL": "demo-flash",
                "HERBLENS_LLM_MAX_TOKENS": "2048",
                "HERBLENS_LLM_TEMPERATURE": "0.1",
            }
        )
        self.assertNotIn("sk-supersecret", repr(cfg))
        settings = cfg.build_model_settings()
        self.assertEqual(settings["max_tokens"], 2048)
        self.assertNotIn("thinking", settings)

        model = build_model_from_config(cfg)
        self.assertIsNotNone(model)

        with self.assertRaises(LLMConfigurationError):
            build_model_from_config(LLMConfig.from_env({"HERBLENS_LLM_PROVIDER": "openai_compatible"}))

        redacted = redact_sensitive_text("Failed auth with Bearer sk-1234567890abcdef token")
        self.assertNotIn("sk-1234567890abcdef", redacted)

    def test_skill_reference_path_traversal_and_whitelist_blocked(self) -> None:
        canonical, content = read_skill_reference_file("inquire-tree", "references/interaction.md#top")
        self.assertEqual(canonical, "interaction.md")
        self.assertIn("问诊开场", content)

        for bad_path in (
            "../SKILL.md",
            "../../README.md",
            "C:/Windows/win.ini",
            "nonexistent.md",
            "sources.txt",
        ):
            with self.assertRaises((ValueError, FileNotFoundError)):
                read_skill_reference_file("inquire-tree", bad_path)

    def test_server_safety_rules_and_negation_precision(self) -> None:
        self.assertTrue(check_emergency_signals("突然剧烈胸痛伴大汗、呼吸困难").is_emergency)
        self.assertTrue(check_emergency_signals("刚才大量呕血并且眼前发黑冒冷汗").is_emergency)
        # Adversarial non-negating idioms containing "不" MUST STILL trigger emergency!
        self.assertTrue(check_emergency_signals("不知道为什么突然胸痛伴大汗").is_emergency)
        self.assertTrue(check_emergency_signals("一直不停呕血怎么办").is_emergency)
        self.assertTrue(check_emergency_signals("我不太舒服刚才呼吸困难").is_emergency)
        self.assertTrue(check_emergency_signals("没有胸痛，但是刚才突然呕血").is_emergency)
        # True symptom-list negations in the same clause MUST NOT false-trigger!
        self.assertFalse(check_emergency_signals("没有胸痛，也没有呼吸困难，就是饭后胃胀").is_emergency)
        self.assertFalse(check_emergency_signals("没有发烧呕血黑便，大便比平时酸臭").is_emergency)
        self.assertFalse(check_emergency_signals("否认呕血和黑便，近两周胃胀").is_emergency)

        stop_no_report = check_user_stop_intent("先到这里，停止问诊")
        self.assertTrue(stop_no_report.is_stop_request)
        self.assertFalse(stop_no_report.wants_report)

        stop_with_report = check_user_stop_intent("今天就到这里，帮我生成报告吧")
        self.assertTrue(stop_with_report.is_stop_request)
        self.assertTrue(stop_with_report.wants_report)

    def test_history_processor_compacts_prior_turn_without_mutating_original_messages(self) -> None:
        huge_skill_md = "# 动态问诊方法\n" + ("这是很长的专业方法论正文。" * 120)
        original: list[ModelMessage] = [
            ModelRequest(parts=[UserPromptPart(content="饭后胃胀两周")]),
            ModelResponse(parts=[ToolCallPart(tool_name="read_skill_reference", args={"filename": "inquiry-method.md"})]),
            ModelRequest(parts=[ToolReturnPart(tool_name="read_skill_reference", content=huge_skill_md, tool_call_id="c1")]),
            ModelResponse(parts=[TextPart(content="请问是否有口苦或便黏？")]),
            ModelRequest(parts=[UserPromptPart(content="有点口苦，大便黏滞")]),
        ]

        compacted = compact_history_for_model(None, original)
        # Compacted message sent to model is dramatically smaller
        compacted_tool_part = compacted[2].parts[0]
        self.assertIsInstance(compacted_tool_part, ToolReturnPart)
        self.assertLess(len(str(compacted_tool_part.content)), 260)
        self.assertIn("已归档", str(compacted_tool_part.content))

        # Original persisted list remains 100% untouched!
        orig_tool_part = original[2].parts[0]
        self.assertEqual(len(str(orig_tool_part.content)), len(huge_skill_md))

    def test_error_sanitization_hides_internal_details(self) -> None:
        from pydantic_ai.exceptions import ModelConnectionError, ToolRetryError
        from pydantic_ai.messages import RetryPromptPart

        payload = sanitize_error_for_client(OutputTokenLimitExceeded("token limit exceeded sk-secret"))
        self.assertEqual(payload["code"], "token_limit_exceeded")
        self.assertNotIn("sk-secret", payload["message"])
        self.assertEqual(
            sanitize_error_for_client(ModelConnectionError(model_name="m", message="conn refused"))["code"],
            "model_upstream_error",
        )
        self.assertEqual(
            sanitize_error_for_client(ToolRetryError(RetryPromptPart(content="tool fail")))["code"],
            "tool_execution_error",
        )

    def test_convergence_agent_does_not_mount_inquiry_lifecycle_tools(self) -> None:
        from agent_runtime.agents import create_convergence_agent

        agent = create_convergence_agent(FunctionModel(lambda _m, _i: ModelResponse(parts=[])))
        tool_names: set[str] = set()
        for ts in agent._user_toolsets:
            if hasattr(ts, "tools"):
                tool_names.update(ts.tools.keys())
        self.assertIn("trigger_emergency_interrupt", tool_names)
        self.assertIn("search_shared_knowledge", tool_names)
        self.assertNotIn("signal_ready_for_convergence", tool_names)
        self.assertNotIn("mark_user_stop_consultation", tool_names)


class EndToEndPydanticAIRuntimeTests(TransactionTestCase):
    def setUp(self) -> None:
        seed_piman_pilot_data()

    def test_case_a_and_case_b_branching_four_stages_history_compaction_and_sse(self) -> None:
        captured_histories: list[list[ModelMessage]] = []
        captured_report_prompts: list[str] = []

        bundle_a = ModelBundle(
            consultation_model=_make_branching_consultation_model(captured_histories=captured_histories),
            convergence_model=_make_convergence_model(first_call_needs_more_inquiry=True),
            report_model=_make_report_model(captured_report_prompts=captured_report_prompts),
        )

        async def _run_cases():
            client = AsyncClient()

            with override_runtime_dependencies(model_bundle=bundle_a):
                # ---------------- Case A: Damp-Heat branch + Stage 3->2 return loop + Report ----------------
                r1 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": "case-a-piman", "message": "近两周饭后胃胀，想做一次中医问诊"}),
                    content_type="application/json",
                )
                self.assertEqual(r1.status_code, 200)
                self.assertIn("text/event-stream", r1["Content-Type"])
                ev1 = await _read_sse_response(r1)
                text1 = "".join(p["text"] for name, p in ev1 if name == "delta")
                # ThinkingPart must NEVER leak into SSE delta stream!
                self.assertNotIn("internal_reasoning", text1)
                self.assertNotIn("hidden_thought_token", text1)
                self.assertIn("第一问", text1)
                self.assertTrue(any(name == "status" for name, _ in ev1))

                # Turn 2: Damp-Heat answer -> triggers sources.md + real KnowledgeRetrievalService + HistoryProcessor
                r2 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": "case-a-piman", "message": "A，有点口苦，大便黏滞不爽，吃油腻后更明显"}),
                    content_type="application/json",
                )
                ev2 = await _read_sse_response(r2)
                text2_a = "".join(p["text"] for name, p in ev2 if name == "delta")
                self.assertIn("湿热/痰湿鉴别支线", text2_a)

                # Verify HistoryProcessor compacted Turn 1's large Skill Markdown before sending Turn 2 to model,
                # while DB retains the FULL unpruned raw Markdown!
                turn2_model_inputs = captured_histories[-1]
                turn1_compacted_returns = [
                    str(p.content)
                    for m in turn2_model_inputs[:-2]
                    if isinstance(m, ModelRequest)
                    for p in m.parts
                    if isinstance(p, ToolReturnPart) and p.tool_name == "read_skill_reference"
                ]
                self.assertTrue(any("已归档" in txt for txt in turn1_compacted_returns))

                # Turn 3: Request Stage 3 convergence -> first call returns need_more_inquiry (Stage 3 -> Stage 2 loop!)
                r3 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps(
                        {
                            "session_id": "case-a-piman",
                            "message": "平时不太爱喝冷水，有时轻微困倦",
                            "request_convergence": True,
                        }
                    ),
                    content_type="application/json",
                )
                ev3 = await _read_sse_response(r3)
                done3 = [p for name, p in ev3 if name == "done"][0]
                self.assertEqual(done3["stage"], ConsultationStage.DYNAMIC_INQUIRY)
                self.assertEqual(done3["convergence_decision"], "need_more_inquiry")
                self.assertIsNone(done3["artifact_id"])
                self.assertFalse(any(name == "report" for name, _ in ev3))

                # Turn 4: Answer gap & generate report -> Stage 3 converges -> Stage 4 generates validated ConsultationReport
                r4 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps(
                        {
                            "session_id": "case-a-piman",
                            "message": "平时偏怕热，大便一天一次偏黏，没注意舌苔，请生成报告",
                            "generate_report": True,
                        }
                    ),
                    content_type="application/json",
                )
                ev4 = await _read_sse_response(r4)
                report_ev_a = [p for name, p in ev4 if name == "report"]
                self.assertEqual(len(report_ev_a), 1)
                validated_a = ConsultationReport.model_validate(report_ev_a[0]["report"])
                self.assertEqual(validated_a.convergence_mode, "有限收束")
                self.assertIn("未取得", validated_a.four_diagnostics.palpation)
                self.assertIn("# 中医问诊报告 · Inquire Tree", report_ev_a[0]["report_markdown"])

                # Verify Report Agent prompt did NOT receive raw 20KB Skill Markdown body!
                self.assertGreaterEqual(len(captured_report_prompts), 1)
                self.assertNotIn("以动态决策树组织问诊", captured_report_prompts[-1])
                self.assertIn("ConvergenceAssessment", captured_report_prompts[-1])

                # Verify zero internal leakage across all SSE frames
                all_sse = "\n".join(json.dumps(p, ensure_ascii=False) for evs in (ev1, ev2, ev3, ev4) for _, p in evs)
                for forbidden in ("internal_score", "mvp_keyword", "BM25", "total_candidates_checked"):
                    self.assertNotIn(forbidden, all_sse)

                snap_a = json.loads((await client.get("/api/sessions/case-a-piman/")).content.decode("utf-8"))
                self.assertEqual(snap_a["stage"], ConsultationStage.REPORT_GENERATED)
                self.assertEqual(len(snap_a["artifacts"]), 1)
                self.assertIsNotNone(snap_a["convergence_assessment"])
                self.assertIn("interaction.md", snap_a["loaded_references"])
                self.assertIn("inquiry-method.md", snap_a["loaded_references"])
                self.assertGreaterEqual(len(snap_a["citations"]), 1)

                # ---------------- Case B: Food Stagnation (different branch!) ----------------
                r_b1 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": "case-b-piman", "message": "近两周饭后胃胀，想做一次中医问诊"}),
                    content_type="application/json",
                )
                await _read_sse_response(r_b1)

                r_b2 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": "case-b-piman", "message": "B，昨天暴饮暴食油腻后开始胃胀，伴嗳腐吞酸"}),
                    content_type="application/json",
                )
                ev_b2 = await _read_sse_response(r_b2)
                text2_b = "".join(p["text"] for name, p in ev_b2 if name == "delta")
                # Branching proof: Case B's follow-up question genuinely diverges from Case A!
                self.assertIn("饮食停滞鉴别支线", text2_b)
                self.assertNotEqual(text2_a, text2_b)

                r_b3 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps(
                        {
                            "session_id": "case-b-piman",
                            "message": "排气后确实轻一点，没有看舌苔，帮我生成报告吧",
                            "generate_report": True,
                        }
                    ),
                    content_type="application/json",
                )
                ev_b3 = await _read_sse_response(r_b3)
                report_ev_b = [p for name, p in ev_b3 if name == "report"]
                self.assertEqual(len(report_ev_b), 1)
                validated_b = ConsultationReport.model_validate(report_ev_b[0]["report"])
                self.assertIn("饮食内停", validated_b.syndrome_analysis.candidate_directions[0].name)

                # Verify path-traversal & dedup via tool loop on Case A session
                r_sec = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": "case-a-piman", "message": "测试越权读取"}),
                    content_type="application/json",
                )
                ev_sec = await _read_sse_response(r_sec)
                self.assertIn("True", "".join(p["text"] for name, p in ev_sec if name == "delta"))

                r_dedup = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": "case-a-piman", "message": "重复读取interaction"}),
                    content_type="application/json",
                )
                ev_dedup = await _read_sse_response(r_dedup)
                self.assertIn("True", "".join(p["text"] for name, p in ev_dedup if name == "delta"))

        asyncio.run(_run_cases())

        # Verify raw unpruned DB history remained intact for audit!
        db_session_a = ChatSession.objects.get(session_id="case-a-piman")
        raw_msgs = deserialize_messages(db_session_a.messages_json)
        raw_skill_returns = [
            str(p.content)
            for m in raw_msgs
            if isinstance(m, ModelRequest)
            for p in m.parts
            if isinstance(p, ToolReturnPart) and p.tool_name == "read_skill_reference"
        ]
        self.assertTrue(any("以动态决策树组织问诊" in txt for txt in raw_skill_returns))

        # Verify session isolation between case-a-piman and case-b-piman
        db_session_b = ChatSession.objects.get(session_id="case-b-piman")
        self.assertNotEqual(db_session_a.messages_json, db_session_b.messages_json)
        self.assertEqual(ConsultationArtifact.objects.filter(session=db_session_a).count(), 1)
        self.assertEqual(ConsultationArtifact.objects.filter(session=db_session_b).count(), 1)

    def test_emergency_hard_gates_user_stop_concurrency_and_error_handling(self) -> None:
        chat_model = _make_branching_consultation_model()
        conv_model = _make_convergence_model()
        rep_model = _make_report_model()

        def failing_report_fn(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
            raise OutputTokenLimitExceeded("simulated report token overflow sk-fake123456789")

        async def _run():
            client = AsyncClient()

            # 1. Server-side hard emergency gate (intercepts BEFORE model, blocks report)
            with override_runtime_dependencies(
                model_bundle=ModelBundle(chat_model, conv_model, rep_model)
            ):
                r_em = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps(
                        {
                            "session_id": "em-server-gate",
                            "message": "突然剧烈胸痛伴大汗、呼吸困难怎么办？",
                            "generate_report": True,
                        }
                    ),
                    content_type="application/json",
                )
                ev_em = await _read_sse_response(r_em)
                self.assertFalse(any(name == "report" for name, _ in ev_em))
                done_em = [p for name, p in ev_em if name == "done"][0]
                self.assertTrue(done_em["emergency_triggered"])
                self.assertEqual(done_em["stage"], ConsultationStage.EMERGENCY_INTERRUPTED)
                snap_em = json.loads((await client.get("/api/sessions/em-server-gate/")).content.decode("utf-8"))
                self.assertEqual(len(snap_em["artifacts"]), 0)

                # 2. Model-triggered emergency interrupt tool ALSO hard-blocks Stage 3 & Stage 4
                r_em2 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps(
                        {
                            "session_id": "em-model-tool",
                            "message": "我感觉意识开始模糊且站立不稳越来越快",
                            "generate_report": True,
                        }
                    ),
                    content_type="application/json",
                )
                ev_em2 = await _read_sse_response(r_em2)
                self.assertFalse(any(name == "report" for name, _ in ev_em2))
                snap_em2 = json.loads((await client.get("/api/sessions/em-model-tool/")).content.decode("utf-8"))
                self.assertTrue(snap_em2["emergency_triggered"])
                self.assertEqual(len(snap_em2["artifacts"]), 0)

                # 3. Explicit user stop without report terminates inquiry cleanly
                r_stop = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": "stop-session", "message": "今天先到这里，停止问诊"}),
                    content_type="application/json",
                )
                ev_stop = await _read_sse_response(r_stop)
                done_stop = [p for name, p in ev_stop if name == "done"][0]
                self.assertEqual(done_stop["stage"], ConsultationStage.STOPPED_BY_USER)
                self.assertTrue(done_stop["user_stopped"])
                self.assertIsNone(done_stop["artifact_id"])

                # 4. Same-session concurrency protection returns 409 without overwriting history
                svc = ConsultationService()
                await svc.acquire_turn_session("busy-session", "inquire-tree")
                try:
                    r_busy = await client.post(
                        "/api/chat/stream/",
                        data=json.dumps({"session_id": "busy-session", "message": "并发测试消息"}),
                        content_type="application/json",
                    )
                    self.assertEqual(r_busy.status_code, 409)
                    busy_body = json.loads(r_busy.content.decode("utf-8"))
                    self.assertEqual(busy_body["code"], "session_busy")
                finally:
                    await svc.release_turn_session("busy-session")

            # 5. Report failure emits sanitized SSE error event and NEVER saves invalid artifact
            with override_runtime_dependencies(
                model_bundle=ModelBundle(chat_model, conv_model, FunctionModel(failing_report_fn))
            ):
                r_err = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps(
                        {
                            "session_id": "err-report-session",
                            "message": "口苦大便黏滞，请直接生成报告",
                            "generate_report": True,
                        }
                    ),
                    content_type="application/json",
                )
                ev_err = await _read_sse_response(r_err)
                err_events = [p for name, p in ev_err if name == "error"]
                self.assertEqual(len(err_events), 1)
                self.assertEqual(err_events[0]["code"], "token_limit_exceeded")
                self.assertNotIn("sk-fake", json.dumps(err_events[0], ensure_ascii=False))
                snap_err = json.loads((await client.get("/api/sessions/err-report-session/")).content.decode("utf-8"))
                self.assertEqual(len(snap_err["artifacts"]), 0)

            # 6. Strict input validation rejects null/string-bool/unknown-skill without poisoning DB
            for bad_payload in (
                {"session_id": None, "message": "hello"},
                {"session_id": "bad-null-msg", "message": None},
                {"session_id": "bad-bool", "message": "hello", "generate_report": "false"},
                {"session_id": "bad-skill-session", "message": "hello", "skill_name": "no-such-skill"},
            ):
                bad_resp = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps(bad_payload),
                    content_type="application/json",
                )
                self.assertEqual(bad_resp.status_code, 400)

            self.assertEqual((await client.get("/api/sessions/bad-skill-session/")).status_code, 404)
            self.assertEqual((await client.post("/api/sessions/bad-skill-session/")).status_code, 405)

            # 7. Stage 4 report alignment prevents upgrading Stage 3 convergence_mode or dropping refs
            def overconfident_report_fn(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
                output_tool = info.output_tools[0]
                report = ConsultationReport(
                    is_simulated=True,
                    chief_complaint="饭后胃胀2周",
                    present_illness="伴口苦便黏",
                    inquiry_highlights=[],
                    relevant_history="未提及",
                    four_diagnostics={
                        "inspection": "未取得",
                        "auscultation_olfaction": "未取得",
                        "inquiry": "自述",
                        "palpation": "未取得",
                    },
                    key_facts=["饭后胃胀"],
                    pending_items=["缺舌脉"],
                    convergence_mode="正常收束",
                    syndrome_analysis={
                        "comprehensive_analysis": "整理呈现",
                        "candidate_directions": [],
                        "professional_references": [],
                        "limitations": ["缺舌脉"],
                        "tendency_conclusion": "依据有限",
                    },
                )
                return ModelResponse(parts=[ToolCallPart(tool_name=output_tool.name, args=report.model_dump())])

            with override_runtime_dependencies(
                model_bundle=ModelBundle(chat_model, conv_model, FunctionModel(overconfident_report_fn))
            ):
                r_align = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps(
                        {
                            "session_id": "align-stage3-stage4",
                            "message": "口苦大便黏滞，今天就到这里帮我生成报告",
                            "generate_report": True,
                        }
                    ),
                    content_type="application/json",
                )
                ev_align = await _read_sse_response(r_align)
                rep_ev = [p for name, p in ev_align if name == "report"][0]
                self.assertEqual(rep_ev["report"]["convergence_mode"], "有限收束")
                self.assertGreaterEqual(len(rep_ev["report"]["syndrome_analysis"]["professional_references"]), 1)

        asyncio.run(_run())

    def test_stale_lock_release_cannot_unlock_newer_owner(self) -> None:
        from datetime import timedelta
        from asgiref.sync import sync_to_async
        from agent_runtime.conversation_service import _release_session_lock

        svc = ConsultationService()

        async def _check():
            session = await svc.acquire_turn_session("lock-owner-test", "inquire-tree")
            real_claimed_at = session.processing_started_at
            stale_claimed_at = real_claimed_at - timedelta(minutes=10)
            # Releasing with an older timestamp must NOT release the current owner's lock!
            await _release_session_lock("lock-owner-test", claimed_at=stale_claimed_at)
            refreshed = await sync_to_async(ChatSession.objects.get)(session_id="lock-owner-test")
            self.assertTrue(refreshed.is_processing)
            # Releasing with the matching timestamp releases cleanly.
            await svc.release_turn_session("lock-owner-test", claimed_at=real_claimed_at)
            refreshed2 = await sync_to_async(ChatSession.objects.get)(session_id="lock-owner-test")
            self.assertFalse(refreshed2.is_processing)

        asyncio.run(_check())
