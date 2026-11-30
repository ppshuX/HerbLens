"""Comprehensive deterministic FunctionModel test suite for HerbLens Pydantic AI Runtime.

Covers consultation acceptance criteria plus regression tests for session ownership, durable
emergency interruption, paired clinical negation, evidence-grounded reports, authorized_local
outbound policy, refusal intent, post-compaction Skill re-read, and fencing-token atomic writes
at $0 API cost.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from datetime import timedelta
from pathlib import Path
from typing import Any

from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.test import AsyncClient, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from pydantic_ai.exceptions import ModelConnectionError, OutputTokenLimitExceeded, ToolRetryError
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaThinkingPart, DeltaToolCall, FunctionModel

from accounts.models import Account
from agent_runtime.conversation_service import (
    ConsultationService,
    TurnExecutionState,
    _persist_fenced_checkpoint,
    _release_account_session_lock,
    _save_fenced_consultation_artifact,
    override_runtime_dependencies,
)
from agent_runtime.dependencies import ConsultationStage
from agent_runtime.history import (
    compact_history_for_model,
    deserialize_messages,
    extract_dialogue_transcript,
)
from agent_runtime.model_provider import (
    LLMConfig,
    LLMConfigurationError,
    ModelBundle,
    build_model_from_config,
)
from agent_runtime.models import ChatSession, ConsultationArtifact, ObserverJob
from agent_runtime.observer import ObserverWorker
from agent_runtime.temporary_service import TemporaryChatService, validate_temporary_request_body
from agent_runtime.safety import check_emergency_signals, check_user_stop_intent
from agent_runtime.schemas import (
    ConsultationReport,
    ConvergenceAssessment,
    ReportNarrativeFields,
    ground_convergence_assessment,
)
from agent_runtime.skill_loader import read_skill_reference_file
from agent_runtime.streaming import (
    SessionLockLostError,
    redact_sensitive_text,
    sanitize_error_for_client,
)
from knowledge.management.commands.seed_piman_pilot import seed_piman_pilot_data
from knowledge.models import Document
from knowledge.services.documents import register_document


async def _make_authed_client(display_name: str = "") -> tuple[AsyncClient, Account]:
    account = await sync_to_async(Account.objects.create_user)(display_name=display_name)
    client = AsyncClient()
    await sync_to_async(client.force_login)(account)
    return client, account


async def _create_session_via_api(client: AsyncClient, active_skill: str = "inquire-tree") -> str:
    resp = await client.post(
        "/api/sessions/",
        data=json.dumps({"active_skill": active_skill}),
        content_type="application/json",
    )
    assert resp.status_code == 201, f"create session failed: {resp.status_code} {resp.content!r}"
    return json.loads(resp.content.decode("utf-8"))["session_id"]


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
    captured_histories: list[list[ModelMessage]] | None = None,
    call_counter: dict[str, int] | None = None,
) -> FunctionModel:
    """Deterministic multi-turn model implementing Case A & Case B branching + tool probes."""

    async def stream_fn(messages: list[ModelMessage], info: AgentInfo):
        if call_counter is not None:
            call_counter["calls"] = call_counter.get("calls", 0) + 1
        if captured_histories is not None:
            captured_histories.append(list(messages))

        latest_user, tool_returns, tool_outputs = _latest_turn_context(messages)

        # Subtle model-detected emergency escalation
        if "意识开始模糊且站立不稳越来越快" in latest_user:
            if "trigger_emergency_interrupt" not in tool_returns:
                yield {
                    0: DeltaToolCall(
                        name="trigger_emergency_interrupt",
                        json_args=json.dumps({"reason": "病情迅速恶化伴意识改变线索"}, ensure_ascii=False),
                    )
                }
                return
            yield "检测到您存在迅速恶化的高风险信号，请立即拨打急救电话或就近急诊。"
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

        # Re-read compacted long Skill reference (inquiry-method.md) vs same-turn dedup vs uncompacted short file
        if "测试压缩后重读" in latest_user:
            if tool_returns.count("read_skill_reference") == 0:
                yield {0: DeltaToolCall(name="read_skill_reference", json_args='{"filename":"inquiry-method.md"}')}
                return
            if tool_returns.count("read_skill_reference") == 1:
                first_body = tool_outputs.get("read_skill_reference", "")
                if "以动态决策树组织问诊" not in first_body:
                    yield f"REREAD_FAILED:{first_body[:80]}"
                    return
                # Same-turn second read of inquiry-method.md should deduplicate, and short interaction.md stays deduped
                yield {0: DeltaToolCall(name="read_skill_reference", json_args='{"filename":"inquiry-method.md"}')}
                yield {1: DeltaToolCall(name="read_skill_reference", json_args='{"filename":"interaction.md"}')}
                return
            yield "REREAD_AND_DEDUP_OK"
            return

        # Refusal of report / continue inquiry
        if "先别生成报告" in latest_user and "signal_ready_for_convergence" not in tool_returns:
            yield {0: DeltaToolCall(name="signal_ready_for_convergence", json_args='{"reason":"fixture"}')}
            return
        if "先别生成报告" in latest_user or "不想结束问诊" in latest_user:
            yield "好的，暂不生成报告，我们继续问诊：请问您近期睡眠与情志如何？"
            return

        # Final follow-up turn before convergence
        yield "已记录您的补充说明，接下来将按独立收束流程进行综合整理。"

    return FunctionModel(stream_function=stream_fn)


def _make_convergence_model(
    *,
    first_call_needs_more_inquiry: bool = False,
    fabricate_unconsulted_refs: bool = False,
) -> FunctionModel:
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
                professional_references=["痞满中医诊疗专家共识（2023） · 2024, 32(5):363-369 · §3.1–§3.7 pp.364–365 · doc-piman-consensus-2023"],
                limitations=["重要可取得信息尚待核实"],
                tendency_conclusion="暂需补充关键问诊信息后再作最终收束。",
            )
            return ModelResponse(parts=[ToolCallPart(tool_name=output_tool.name, args=assessment.model_dump())])

        if fabricate_unconsulted_refs:
            assessment = ConvergenceAssessment(
                decision="limited_convergence",
                convergence_mode="有限收束",
                key_facts=["饭后轻微不适"],
                unresolved_contradictions=[],
                pending_items=["缺少舌脉与检查"],
                comprehensive_analysis="测试模型试图编造未查阅的文献并虚报高倾向。",
                candidate_directions=[
                    {
                        "name": "脾胃湿热证",
                        "tendency_level": "倾向性相对明确",
                        "supporting_evidence": ["饭后不适"],
                        "counter_evidence": ["缺舌脉"],
                    }
                ],
                professional_references=[
                    "痞满中医诊疗专家共识（2023） · 2024, 32(5):363-369 · §3.1–§3.7 pp.364–365 · doc-piman-consensus-2023",
                    "从未查阅的伪造专家共识（2099）",
                ],
                limitations=["线上无法望闻切诊"],
                tendency_conclusion="倾向参考，不构成临床确诊。",
            )
            return ModelResponse(parts=[ToolCallPart(tool_name=output_tool.name, args=assessment.model_dump())])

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
                professional_references=["痞满中医诊疗专家共识（2023） · 2024, 32(5):363-369 · §3.1–§3.7 pp.364–365 · doc-piman-consensus-2023"],
                limitations=["线上无法完成望诊、闻诊、切诊与胃镜检查"],
                tendency_conclusion="存在一定饮食内停倾向，但四诊依据有限，仅供健康参考，不构成临床确诊。",
            )
            return ModelResponse(parts=[ToolCallPart(tool_name=output_tool.name, args=assessment.model_dump())])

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
                "痞满中医诊疗专家共识（2023） · 2024, 32(5):363-369 · §3.1–§3.7 pp.364–365 · doc-piman-consensus-2023",
                "功能性消化不良中西医结合诊疗专家共识 · T/CAIM 003—2025 / 期刊版 2025, 33(11):1004-1015 · §6.1–§6.5 pp.1006–1007 · doc-fd-caim-2025",
                "从未查阅的伪造指南（2029）",
            ],
            limitations=["线上无法完成望舌、切脉及按诊", "仅作健康信息参考，不构成临床确诊"],
            tendency_conclusion="存在一定脾胃湿热倾向，但关键四诊资料缺失，暂不能作为确定诊断结论。",
        )
        return ModelResponse(parts=[ToolCallPart(tool_name=output_tool.name, args=assessment.model_dump())])

    return FunctionModel(sync_fn)


def _make_report_model(*, captured_report_prompts: list[str] | None = None) -> FunctionModel:
    """Deterministic Stage 4 ReportAgent FunctionModel outputting ONLY ReportNarrativeFields."""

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

        is_case_b = "嗳腐吞酸" in prompt_text or "暴饮暴食" in prompt_text
        if is_case_b:
            narrative = ReportNarrativeFields(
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
            )
        else:
            narrative = ReportNarrativeFields(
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
            )
        return ModelResponse(parts=[ToolCallPart(tool_name=output_tool.name, args=narrative.model_dump())])

    return FunctionModel(sync_fn)


class UnitConfigSafetyAndHistoryTests(TestCase):
    def test_model_provider_env_config_destination_and_secret_redaction(self) -> None:
        remote_cfg = LLMConfig.from_env(
            {
                "HERBLENS_LLM_PROVIDER": "openai_compatible",
                "HERBLENS_LLM_BASE_URL": "https://api.example.test/v1",
                "HERBLENS_LLM_API_KEY": "sk-supersecret123456789",
                "HERBLENS_LLM_MODEL": "demo-flash",
                "HERBLENS_LLM_MAX_TOKENS": "2048",
                "HERBLENS_LLM_TEMPERATURE": "0.1",
            }
        )
        self.assertTrue(remote_cfg.is_remote_destination)
        self.assertNotIn("sk-supersecret", repr(remote_cfg))
        self.assertEqual(remote_cfg.build_model_settings()["max_tokens"], 2048)
        self.assertIsNotNone(build_model_from_config(remote_cfg))

        local_ollama_cfg = LLMConfig.from_env(
            {
                "HERBLENS_LLM_PROVIDER": "ollama",
                "HERBLENS_LLM_BASE_URL": "http://127.0.0.1:11434/v1",
                "HERBLENS_LLM_MODEL": "gemma4:e4b",
            }
        )
        self.assertFalse(local_ollama_cfg.is_remote_destination)

        remote_ollama_cfg = LLMConfig.from_env(
            {
                "HERBLENS_LLM_PROVIDER": "ollama",
                "HERBLENS_LLM_BASE_URL": "https://ollama.remote.example/v1",
                "HERBLENS_LLM_MODEL": "gemma4:e4b",
            }
        )
        self.assertTrue(remote_ollama_cfg.is_remote_destination)

        with self.assertRaises(LLMConfigurationError):
            build_model_from_config(LLMConfig.from_env({"HERBLENS_LLM_PROVIDER": "openai_compatible"}))

        self.assertNotIn("sk-1234567890abcdef", redact_sensitive_text("Bearer sk-1234567890abcdef"))

    def test_skill_reference_path_traversal_and_whitelist_blocked(self) -> None:
        canonical, content = read_skill_reference_file("inquire-tree", "references/interaction.md#top")
        self.assertEqual(canonical, "interaction.md")
        self.assertIn("问诊开场", content)

        for bad_path in ("../SKILL.md", "../../README.md", "C:/Windows/win.ini", "nonexistent.md", "sources.txt"):
            with self.assertRaises((ValueError, FileNotFoundError)):
                read_skill_reference_file("inquire-tree", bad_path)

    def test_server_safety_rules_and_paired_negation_counterexamples(self) -> None:
        # Affirmative emergencies + paired cause-negation / prior-symptom-negation counterexamples
        for emergency_text in (
            "突然剧烈胸痛伴大汗、呼吸困难",
            "刚才大量呕血并且眼前发黑冒冷汗",
            "没有诱因就呕血",
            "没有发烧就是喘不过气",
            "没有胸痛只是呼吸困难",
            "没有明显诱因突然吐血",
            "没有外伤却咯血",
            "不知道为什么突然胸痛伴大汗",
            "一直不停呕血怎么办",
            "我不太舒服刚才呼吸困难",
            "没有胸痛，但是刚才突然呕血",
        ):
            self.assertTrue(
                check_emergency_signals(emergency_text).is_emergency,
                f"Expected emergency=True for: {emergency_text}",
            )

        # True symptom negations MUST NOT false-trigger
        for safe_negated_text in (
            "没有胸痛，也没有呼吸困难，就是饭后胃胀",
            "没有发烧呕血黑便，大便比平时酸臭",
            "否认呕血和黑便，近两周胃胀",
            "无胸痛、呕血或黑便",
        ):
            self.assertFalse(
                check_emergency_signals(safe_negated_text).is_emergency,
                f"Expected emergency=False for: {safe_negated_text}",
            )

    def test_stop_and_report_intent_prioritizes_explicit_refusal(self) -> None:
        refuse_report = check_user_stop_intent("先别生成报告，请继续问")
        self.assertFalse(refuse_report.wants_report)
        self.assertFalse(refuse_report.is_stop_request)

        refuse_stop = check_user_stop_intent("我不想结束问诊，继续问吧")
        self.assertFalse(refuse_stop.is_stop_request)
        self.assertFalse(refuse_stop.wants_report)

        stop_no_report = check_user_stop_intent("先到这里，停止问诊")
        self.assertTrue(stop_no_report.is_stop_request)
        self.assertFalse(stop_no_report.wants_report)

        stop_with_report = check_user_stop_intent("今天就到这里，帮我生成报告吧")
        self.assertTrue(stop_with_report.is_stop_request)
        self.assertTrue(stop_with_report.wants_report)

    def test_ground_convergence_assessment_enforces_evidence_traceability(self) -> None:
        raw = ConvergenceAssessment(
            decision="limited_convergence",
            convergence_mode="有限收束",
            key_facts=["胃胀"],
            pending_items=["缺舌脉"],
            comprehensive_analysis="测试",
            candidate_directions=[
                {
                    "name": "脾胃湿热证",
                    "tendency_level": "倾向性相对明确",
                    "supporting_evidence": ["胃胀"],
                    "counter_evidence": [],
                }
            ],
            professional_references=[
                "痞满中医诊疗专家共识（2023） · 2024, 32(5):363-369 · §3.1–§3.7 pp.364–365 · doc-piman-consensus-2023",
                "未查阅的伪造文献（2099）",
            ],
            limitations=["缺舌脉"],
            tendency_conclusion="倾向参考",
        )

        # Case 1: Zero consulted citations -> strip ALL refs, add honesty limitation, downgrade high tier
        grounded_empty = ground_convergence_assessment(raw, [])
        self.assertEqual(grounded_empty.professional_references, [])
        self.assertTrue(any("未实际查阅" in lim for lim in grounded_empty.limitations))
        self.assertEqual(grounded_empty.candidate_directions[0].tendency_level, "存在一定倾向，但依据有限")

        self.assertNotIn("倾向性相对明确", grounded_empty.tendency_conclusion)
        for mismatched in ("痞满中医诊疗专家共识（2015）（p.1）", "未查阅的另一本书"):
            assessment = raw.model_copy(update={
                "professional_references": [mismatched], "tendency_conclusion": "倾向性相对明确",
            })
            result = ground_convergence_assessment(assessment, [raw.professional_references[0]])
            self.assertEqual(result.professional_references, [])
            self.assertNotIn("倾向性相对明确", result.tendency_conclusion)
            self.assertNotEqual(result.candidate_directions[0].tendency_level, "倾向性相对明确")

        # Case 2: Only one real citation retrieved -> keep real citation, strip fabricated one
        grounded_partial = ground_convergence_assessment(
            raw,
            ["痞满中医诊疗专家共识（2023） · 2024, 32(5):363-369 · §3.1–§3.7 pp.364–365 · doc-piman-consensus-2023"],
        )
        self.assertEqual(
            grounded_partial.professional_references,
            ["痞满中医诊疗专家共识（2023） · 2024, 32(5):363-369 · §3.1–§3.7 pp.364–365 · doc-piman-consensus-2023"],
        )

    def test_history_processor_compacts_prior_turn_without_mutating_original_and_transcript_is_honest(self) -> None:
        huge_skill_md = "# 动态问诊方法\n" + ("这是很长的专业方法论正文。" * 120)
        original: list[ModelMessage] = [
            ModelRequest(parts=[UserPromptPart(content="饭后胃胀两周，测试标识ID-SYNTH-991")]),
            ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="read_skill_reference",
                        args={"filename": "inquiry-method.md"},
                        tool_call_id="c1",
                    )
                ]
            ),
            ModelRequest(parts=[ToolReturnPart(tool_name="read_skill_reference", content=huge_skill_md, tool_call_id="c1")]),
            ModelResponse(parts=[TextPart(content="请问是否有口苦或便黏？")]),
            ModelRequest(parts=[UserPromptPart(content="有点口苦，大便黏滞")]),
        ]

        compacted = compact_history_for_model(None, original)
        compacted_tool_part = compacted[2].parts[0]
        self.assertIsInstance(compacted_tool_part, ToolReturnPart)
        self.assertLess(len(str(compacted_tool_part.content)), 260)
        self.assertIn("重新读取", str(compacted_tool_part.content))
        # Original persisted list remains untouched
        self.assertEqual(len(str(original[2].parts[0].content)), len(huge_skill_md))

        # extract_dialogue_transcript strips tool payloads and preserves dialogue verbatim (no PII claim)
        transcript = extract_dialogue_transcript(original)
        self.assertIn("ID-SYNTH-991", transcript)
        self.assertNotIn("这是很长的专业方法论正文", transcript)

    def test_error_sanitization_and_convergence_tool_scope(self) -> None:
        payload = sanitize_error_for_client(OutputTokenLimitExceeded("token limit exceeded sk-secret"))
        self.assertEqual(payload["code"], "token_limit_exceeded")
        self.assertNotIn("sk-secret", payload["message"])
        self.assertEqual(
            sanitize_error_for_client(ModelConnectionError(model_name="m", message="conn refused"))["code"],
            "model_upstream_error",
        )
        self.assertEqual(
            sanitize_error_for_client(
                ToolRetryError(ToolReturnPart(tool_name="x", content="tool fail", tool_call_id="c1", outcome="retried"))
            )["code"],
            "tool_execution_error",
        )
        self.assertEqual(
            sanitize_error_for_client(SessionLockLostError("lost"))["code"],
            "session_lock_lost",
        )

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

    def test_session_ownership_isolation_between_anonymous_clients_and_authenticated_users(self) -> None:
        bundle = ModelBundle(
            consultation_model=_make_branching_consultation_model(),
            convergence_model=_make_convergence_model(),
            report_model=_make_report_model(),
        )

        async def _run():
            anon_client = AsyncClient()
            c_alice, _ = await _make_authed_client("Alice")
            c_bob, _ = await _make_authed_client("Bob")

            with override_runtime_dependencies(model_bundle=bundle):
                # 1. Unauthenticated caller cannot access Formal Mode endpoints (401)
                self.assertEqual((await anon_client.get("/api/sessions/")).status_code, 401)
                self.assertEqual(
                    (
                        await anon_client.post(
                            "/api/chat/stream/",
                            data=json.dumps({"message": "饭后胃胀"}),
                            content_type="application/json",
                        )
                    ).status_code,
                    401,
                )

                # 2. Caller-invented nonexistent session_id is rejected (404)
                r_fake = await c_alice.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": "caller-invented-id", "message": "饭后胃胀"}),
                    content_type="application/json",
                )
                self.assertEqual(r_fake.status_code, 404)

                # 3. Alice omits session_id -> server issues session_id bound to Alice's Account
                r_a1 = await c_alice.post(
                    "/api/chat/stream/",
                    data=json.dumps({"message": "近两周饭后胃胀，帮我开始一次中医问诊"}),
                    content_type="application/json",
                )
                self.assertEqual(r_a1.status_code, 200)
                sid_a = r_a1["X-HerbLens-Session-Id"]
                self.assertTrue(sid_a.startswith("cs-"))
                await _read_sse_response(r_a1)

                # Alice can read and continue her own session
                r_a_get = await c_alice.get(f"/api/sessions/{sid_a}/")
                self.assertEqual(r_a_get.status_code, 200)
                r_a2 = await c_alice.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": sid_a, "message": "口苦大便黏滞，请生成报告", "generate_report": True}),
                    content_type="application/json",
                )
                self.assertEqual(r_a2.status_code, 200)
                await _read_sse_response(r_a2)

                # 4. Authenticated Bob CANNOT read, inspect context, or write Alice's session!
                self.assertEqual((await c_bob.get(f"/api/sessions/{sid_a}/")).status_code, 404)
                self.assertEqual((await c_bob.get(f"/api/sessions/{sid_a}/context/")).status_code, 404)
                self.assertEqual(
                    (
                        await c_bob.post(
                            "/api/chat/stream/",
                            data=json.dumps({"session_id": sid_a, "message": "尝试续写他人会话"}),
                            content_type="application/json",
                        )
                    ).status_code,
                    404,
                )

        asyncio.run(_run())

    def test_case_a_and_case_b_branching_reread_after_compaction_and_grounded_report(self) -> None:
        captured_histories: list[list[ModelMessage]] = []
        captured_report_prompts: list[str] = []

        bundle = ModelBundle(
            consultation_model=_make_branching_consultation_model(captured_histories=captured_histories),
            convergence_model=_make_convergence_model(first_call_needs_more_inquiry=True),
            report_model=_make_report_model(captured_report_prompts=captured_report_prompts),
        )

        async def _run_cases():
            client, _ = await _make_authed_client("CaseRunner")

            with override_runtime_dependencies(model_bundle=bundle):
                # ---------------- Case A: Damp-Heat branch + compaction re-read + Stage 3->2 loop + Report ----------------
                sid_a = await _create_session_via_api(client)
                r1 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": sid_a, "message": "近两周饭后胃胀，想做一次中医问诊"}),
                    content_type="application/json",
                )
                self.assertEqual(r1.status_code, 200)
                ev1 = await _read_sse_response(r1)
                text1 = "".join(p["text"] for name, p in ev1 if name == "delta")
                self.assertNotIn("internal_reasoning", text1)
                self.assertNotIn("hidden_thought_token", text1)
                self.assertIn("第一问", text1)

                # Turn 2: Damp-Heat branch + Knowledge tools + HistoryProcessor compaction check
                r2 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": sid_a, "message": "A，有点口苦，大便黏滞不爽，吃油腻后更明显"}),
                    content_type="application/json",
                )
                ev2 = await _read_sse_response(r2)
                text2_a = "".join(p["text"] for name, p in ev2 if name == "delta")
                self.assertIn("湿热/痰湿鉴别支线", text2_a)

                # Verify HistoryProcessor compacted Turn 1's large Skill Markdown before Turn 2
                turn2_model_inputs = captured_histories[-1]
                turn1_compacted = [
                    str(p.content)
                    for m in turn2_model_inputs[:-2]
                    if isinstance(m, ModelRequest)
                    for p in m.parts
                    if isinstance(p, ToolReturnPart) and p.tool_name == "read_skill_reference"
                ]
                self.assertTrue(any("重新读取" in txt for txt in turn1_compacted))

                # Verify compacted long Skill file (inquiry-method.md) CAN be re-read on demand while same-turn dedups!
                r_reread = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": sid_a, "message": "测试压缩后重读"}),
                    content_type="application/json",
                )
                ev_reread = await _read_sse_response(r_reread)
                self.assertIn("REREAD_AND_DEDUP_OK", "".join(p["text"] for name, p in ev_reread if name == "delta"))

                # Path-traversal guard check via active Skill tool loop
                r_sec = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps({"session_id": sid_a, "message": "测试越权读取"}),
                    content_type="application/json",
                )
                ev_sec = await _read_sse_response(r_sec)
                self.assertIn("True", "".join(p["text"] for name, p in ev_sec if name == "delta"))

                # Turn 3: Stage 3 returns need_more_inquiry (Stage 3 -> Stage 2 return loop)
                r3 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps(
                        {
                            "session_id": sid_a,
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

                # Turn 4: Generate report -> fabricated source stripped, grounded Stage 3 inherited verbatim by Stage 4
                r4 = await client.post(
                    "/api/chat/stream/",
                    data=json.dumps(
                        {
                            "session_id": sid_a,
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
                # Fabricated source ("从未查阅的伪造指南（2029）") MUST have been stripped!
                self.assertNotIn(
                    "从未查阅的伪造指南（2029）",
                    validated_a.syndrome_analysis.professional_references,
                )
                self.assertTrue(
                    any("痞满中医诊疗专家共识（2023）" in r for r in validated_a.syndrome_analysis.professional_references)
                )
                # Report prompt must NOT contain false "脱敏" claims or raw 20KB Skill Markdown
                self.assertNotIn("脱敏", captured_report_prompts[-1])
                self.assertNotIn("以动态决策树组织问诊", captured_report_prompts[-1])

                # ---------------- Case B: Food Stagnation (different branch) ----------------
                sid_b = await _create_session_via_api(client)
                await _read_sse_response(
                    await client.post(
                        "/api/chat/stream/",
                        data=json.dumps({"session_id": sid_b, "message": "近两周饭后胃胀，想做一次中医问诊"}),
                        content_type="application/json",
                    )
                )
                ev_b2 = await _read_sse_response(
                    await client.post(
                        "/api/chat/stream/",
                        data=json.dumps({"session_id": sid_b, "message": "B，昨天暴饮暴食油腻后开始胃胀，伴嗳腐吞酸"}),
                        content_type="application/json",
                    )
                )
                text2_b = "".join(p["text"] for name, p in ev_b2 if name == "delta")
                self.assertIn("饮食停滞鉴别支线", text2_b)
                self.assertNotEqual(text2_a, text2_b)

                ev_b3 = await _read_sse_response(
                    await client.post(
                        "/api/chat/stream/",
                        data=json.dumps(
                            {
                                "session_id": sid_b,
                                "message": "排气后确实轻一点，没有看舌苔，帮我生成报告吧",
                                "generate_report": True,
                            }
                        ),
                        content_type="application/json",
                    )
                )
                validated_b = ConsultationReport.model_validate([p for name, p in ev_b3 if name == "report"][0]["report"])
                self.assertIn("饮食内停", validated_b.syndrome_analysis.candidate_directions[0].name)

                # Verify raw unpruned DB history remained intact for audit
                db_a = await sync_to_async(ChatSession.objects.get)(session_id=sid_a)
                raw_msgs = deserialize_messages(db_a.messages_json)
                raw_skill_returns = [
                    str(p.content)
                    for m in raw_msgs
                    if isinstance(m, ModelRequest)
                    for p in m.parts
                    if isinstance(p, ToolReturnPart) and p.tool_name == "read_skill_reference"
                ]
                self.assertTrue(any("以动态决策树组织问诊" in txt for txt in raw_skill_returns))

        asyncio.run(_run_cases())

    def test_zero_citations_report_never_lists_fabricated_sources(self) -> None:
        # Counterexample: session never calls Knowledge tools (citations==[]),
        # Stage 3 attempts to list two consensuses and claim "倾向性相对明确".
        async def simple_chat_fn(_messages: list[ModelMessage], _info: AgentInfo):
            yield "收到您的描述，现为您整理阶段性总结。"

        bundle = ModelBundle(
            consultation_model=FunctionModel(stream_function=simple_chat_fn),
            convergence_model=_make_convergence_model(fabricate_unconsulted_refs=True),
            report_model=_make_report_model(),
        )

        async def _run():
            client, _ = await _make_authed_client("ZeroCitations")
            with override_runtime_dependencies(model_bundle=bundle):
                sid = await _create_session_via_api(client)
                ev = await _read_sse_response(
                    await client.post(
                        "/api/chat/stream/",
                        data=json.dumps(
                            {
                                "session_id": sid,
                                "message": "稍微有点胃胀，帮我生成报告吧",
                                "generate_report": True,
                            }
                        ),
                        content_type="application/json",
                    )
                )
                done = [p for name, p in ev if name == "done"][0]
                rep = [p for name, p in ev if name == "report"][0]["report"]
                self.assertEqual(done["citations"], [])
                self.assertEqual(rep["syndrome_analysis"]["professional_references"], [])
                self.assertTrue(any("未实际查阅" in lim for lim in rep["syndrome_analysis"]["limitations"]))
                self.assertEqual(
                    rep["syndrome_analysis"]["candidate_directions"][0]["tendency_level"],
                    "存在一定倾向，但依据有限",
                )

        asyncio.run(_run())

    def test_emergency_tool_persists_immediately_and_survives_model_failure_and_disconnect(self) -> None:
        # Subtest A: Consultation tool triggers emergency, then next model response would fail
        async def emergency_then_crash_chat(messages: list[ModelMessage], _info: AgentInfo):
            _, tool_returns, _ = _latest_turn_context(messages)
            if "trigger_emergency_interrupt" not in tool_returns:
                yield {
                    0: DeltaToolCall(
                        name="trigger_emergency_interrupt",
                        json_args=json.dumps({"reason": "模型检出急性恶化线索"}, ensure_ascii=False),
                    )
                }
                return
            raise RuntimeError("Simulated upstream crash after emergency tool")

        # Subtest B: Stage 3 Convergence tool triggers emergency, then next model response fails
        async def normal_chat(_messages: list[ModelMessage], _info: AgentInfo):
            yield "已收到信息。"

        def emergency_then_crash_convergence(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
            _, tool_returns, _ = _latest_turn_context(messages)
            if "trigger_emergency_interrupt" not in tool_returns:
                return ModelResponse(
                    parts=[
                        ToolCallPart(
                            tool_name="trigger_emergency_interrupt",
                            args={"reason": "收束复核发现急性风险线索"},
                        )
                    ]
                )
            raise RuntimeError("Simulated timeout after Stage 3 emergency tool")

        async def _run():
            client, acc = await _make_authed_client("EmergencyDurability")

            # Subtest A: Consultation Agent tool -> subsequent crash MUST still persist emergency & emit guidance
            with override_runtime_dependencies(
                model_bundle=ModelBundle(
                    consultation_model=FunctionModel(stream_function=emergency_then_crash_chat),
                    convergence_model=_make_convergence_model(),
                    report_model=_make_report_model(),
                )
            ):
                sid_a = await _create_session_via_api(client)
                ev_a = await _read_sse_response(
                    await client.post(
                        "/api/chat/stream/",
                        data=json.dumps({"session_id": sid_a, "message": "症状突然加剧很难受", "generate_report": True}),
                        content_type="application/json",
                    )
                )
                self.assertFalse(any(name == "report" for name, _ in ev_a))
                self.assertFalse(any(name == "error" for name, _ in ev_a))
                text_a = "".join(p["text"] for name, p in ev_a if name == "delta")
                self.assertIn("120", text_a)
                snap_a = json.loads((await client.get(f"/api/sessions/{sid_a}/")).content.decode("utf-8"))
                self.assertEqual(snap_a["stage"], ConsultationStage.EMERGENCY_INTERRUPTED)
                self.assertEqual(snap_a["active_skill"], "")
                self.assertTrue(bool(snap_a["last_emergency_reason"]))
                self.assertEqual(len(snap_a["artifacts"]), 0)

            # Subtest B: Convergence Agent tool -> subsequent timeout MUST still persist emergency & emit guidance
            with override_runtime_dependencies(
                model_bundle=ModelBundle(
                    consultation_model=FunctionModel(stream_function=normal_chat),
                    convergence_model=FunctionModel(emergency_then_crash_convergence),
                    report_model=_make_report_model(),
                )
            ):
                sid_b = await _create_session_via_api(client)
                ev_b = await _read_sse_response(
                    await client.post(
                        "/api/chat/stream/",
                        data=json.dumps({"session_id": sid_b, "message": "请收束并生成报告", "generate_report": True}),
                        content_type="application/json",
                    )
                )
                self.assertFalse(any(name == "report" for name, _ in ev_b))
                self.assertFalse(any(name == "error" for name, _ in ev_b))
                text_b = "".join(p["text"] for name, p in ev_b if name == "delta")
                self.assertIn("急诊", text_b)
                snap_b = json.loads((await client.get(f"/api/sessions/{sid_b}/")).content.decode("utf-8"))
                self.assertEqual(snap_b["stage"], ConsultationStage.EMERGENCY_INTERRUPTED)
                self.assertEqual(snap_b["active_skill"], "")
                self.assertTrue(bool(snap_b["last_emergency_reason"]))
                self.assertEqual(len(snap_b["artifacts"]), 0)

            # Subtest C: Client disconnects mid-stream right after tool succeeds -> DB STILL persisted & lock released!
            svc = ConsultationService(
                model_bundle=ModelBundle(
                    consultation_model=FunctionModel(stream_function=emergency_then_crash_chat),
                    convergence_model=_make_convergence_model(),
                    report_model=_make_report_model(),
                )
            )
            sess_c, token_c, _, _ = await svc.acquire_turn_session(account=acc, initial_skill="inquire-tree")
            gen = svc.stream_turn(account=acc, session=sess_c, lock_token=token_c, user_message="突然加重")
            await anext(gen)
            await gen.aclose()
            db_c = await sync_to_async(ChatSession.objects.get)(session_id=sess_c.session_id)
            self.assertFalse(db_c.is_processing)

            sess_d, token_d, _, _ = await svc.acquire_turn_session(account=acc, initial_skill="inquire-tree")
            gen_d = svc.stream_turn(account=acc, session=sess_d, lock_token=token_d, user_message="突然加重")
            await anext(gen_d)  # status
            await anext(gen_d)  # delta (after tool persisted!)
            await gen_d.aclose()  # disconnect before done!
            db_d = await sync_to_async(ChatSession.objects.get)(session_id=sess_d.session_id)
            self.assertEqual(db_d.stage, ConsultationStage.EMERGENCY_INTERRUPTED)
            self.assertEqual(db_d.active_skill, "")
            self.assertTrue(bool(db_d.last_emergency_reason))
            self.assertFalse(db_d.is_processing)

        asyncio.run(_run())

    def test_authorized_local_document_fulltext_blocked_for_remote_models_allowed_for_local(self) -> None:
        secret_local_phrase = "LOCAL_ONLY_LICENSED_FULLTEXT_BODY_XYZ"
        public_phrase = "PUBLIC_DOMAIN_CLASSIC_BODY_ABC"

        def _make_doc_reader_model(doc_id: str) -> FunctionModel:
            async def stream_fn(messages: list[ModelMessage], _info: AgentInfo):
                _, tool_returns, tool_outputs = _latest_turn_context(messages)
                if "get_source_document" not in tool_returns:
                    yield {
                        0: DeltaToolCall(
                            name="get_source_document",
                            json_args=json.dumps({"document_id": doc_id, "load_local_text": True}),
                        )
                    }
                    return
                yield tool_outputs.get("get_source_document", "")

            return FunctionModel(stream_function=stream_fn)

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=Path(tmp_media)):
                register_document(
                    doc_id="doc-auth-local-policy",
                    title="本地授权内部资料",
                    doc_type=Document.DocType.GUIDELINE,
                    fulltext_status=Document.FulltextStatus.OFFICIAL_LOCAL,
                    license_status=Document.LicenseStatus.AUTHORIZED_LOCAL,
                    verification_status=Document.VerificationStatus.VERIFIED,
                    index_status=Document.IndexStatus.INDEXED,
                    file_bytes=secret_local_phrase.encode("utf-8"),
                    filename="auth_local.txt",
                    file_type="txt",
                )
                register_document(
                    doc_id="doc-public-domain-policy",
                    title="公有领域古籍原文",
                    doc_type=Document.DocType.CLASSIC,
                    fulltext_status=Document.FulltextStatus.OFFICIAL_LOCAL,
                    license_status=Document.LicenseStatus.PUBLIC_DOMAIN,
                    verification_status=Document.VerificationStatus.VERIFIED,
                    index_status=Document.IndexStatus.INDEXED,
                    file_bytes=public_phrase.encode("utf-8"),
                    filename="public_domain.txt",
                    file_type="txt",
                )

                async def _run():
                    acc = await sync_to_async(Account.objects.create_user)()
                    # 1. Remote model MUST NOT receive authorized_local fulltext!
                    remote_bundle = ModelBundle(
                        consultation_model=_make_doc_reader_model("doc-auth-local-policy"),
                        convergence_model=_make_convergence_model(),
                        report_model=_make_report_model(),
                        is_remote_model=True,
                    )
                    remote_svc = ConsultationService(model_bundle=remote_bundle)
                    s1, t1, _, _ = await remote_svc.acquire_turn_session(account=acc, initial_skill="inquire-tree")
                    chunks1 = [c async for c in remote_svc.stream_turn(account=acc, session=s1, lock_token=t1, user_message="查原文")]
                    out1 = b"".join(chunks1).decode("utf-8")
                    self.assertNotIn(secret_local_phrase, out1)
                    self.assertIn("禁止向外部模型传输本地原文全文", out1)

                    # 2. Remote model MAY still read public_domain fulltext
                    remote_pd_svc = ConsultationService(
                        model_bundle=ModelBundle(
                            consultation_model=_make_doc_reader_model("doc-public-domain-policy"),
                            convergence_model=_make_convergence_model(),
                            report_model=_make_report_model(),
                            is_remote_model=True,
                        )
                    )
                    s2, t2, _, _ = await remote_pd_svc.acquire_turn_session(account=acc, initial_skill="inquire-tree")
                    chunks2 = [c async for c in remote_pd_svc.stream_turn(account=acc, session=s2, lock_token=t2, user_message="查古籍")]
                    self.assertIn(public_phrase, b"".join(chunks2).decode("utf-8"))

                    # 3. Local model MAY read authorized_local fulltext
                    local_bundle = ModelBundle(
                        consultation_model=_make_doc_reader_model("doc-auth-local-policy"),
                        convergence_model=_make_convergence_model(),
                        report_model=_make_report_model(),
                        is_remote_model=False,
                    )
                    local_svc = ConsultationService(model_bundle=local_bundle)
                    s3, t3, _, _ = await local_svc.acquire_turn_session(account=acc, initial_skill="inquire-tree")
                    chunks3 = [c async for c in local_svc.stream_turn(account=acc, session=s3, lock_token=t3, user_message="查原文")]
                    self.assertIn(secret_local_phrase, b"".join(chunks3).decode("utf-8"))

                    resumed, token, _, _ = await remote_svc.acquire_turn_session(account=acc, session_id=s3.session_id)
                    self.assertTrue(resumed.requires_local_model)
                    events = [chunk async for chunk in remote_svc.stream_turn(
                        account=acc, session=resumed, lock_token=token, user_message="继续上轮",
                    )]
                    self.assertIn(b"local_model_required", b"".join(events))

                    temporary = TemporaryChatService(model_bundle=local_bundle)
                    temporary_request = validate_temporary_request_body({"message": "查原文", "start_skill": "inquire-tree"})
                    chunks = [part async for part in temporary.stream_temporary_turn(validated_request=temporary_request)]
                    payload = json.loads(next(p for p in chunks if p.startswith(b"event: done")).decode().split("data: ", 1)[1])
                    remote_request = validate_temporary_request_body({"message": "继续", "ephemeral_token": payload["ephemeral_token"]})
                    remote_temp = TemporaryChatService(model_bundle=remote_bundle)
                    chunks = [part async for part in remote_temp.stream_temporary_turn(validated_request=remote_request)]
                    self.assertIn(b"local_model_required", b"".join(chunks))

                    with override_runtime_dependencies(model_bundle=remote_bundle):
                        # Earlier jobs belong to unrelated unrestricted sessions; exercise only this job.
                        job = await s3.observer_jobs.aget()
                        await ObserverJob.objects.filter(pk=job.pk).aupdate(status="running", worker_token="review")
                        handled = await ObserverWorker().process_one_claimed(job, "review")
                        self.assertEqual(handled.status, ObserverJob.Status.NO_OP)

                asyncio.run(_run())

    def test_refusal_intents_stopped_session_skips_llm_fencing_and_validation(self) -> None:
        call_counter = {"calls": 0}
        chat_model = _make_branching_consultation_model(call_counter=call_counter)
        conv_model = _make_convergence_model()
        rep_model = _make_report_model()

        async def _general_reply_fn(_messages: list[ModelMessage], _info: AgentInfo):
            yield "不客气！我们已回到普通对话，有任何日常问题随时问我。"

        general_model = FunctionModel(stream_function=_general_reply_fn)

        async def _run():
            client, acc = await _make_authed_client("RefusalAndFencing")

            with override_runtime_dependencies(
                model_bundle=ModelBundle(
                    consultation_model=chat_model,
                    convergence_model=conv_model,
                    report_model=rep_model,
                    general_model=general_model,
                )
            ):
                sid = await _create_session_via_api(client)

                # Turn 1: Opening
                await _read_sse_response(
                    await client.post(
                        "/api/chat/stream/",
                        data=json.dumps({"session_id": sid, "message": "饭后胃胀两周"}),
                        content_type="application/json",
                    )
                )

                # Refusal priority: "先别生成报告，请继续问" MUST NOT generate a report!
                ev_no_rep = await _read_sse_response(
                    await client.post(
                        "/api/chat/stream/",
                        data=json.dumps({"session_id": sid, "message": "先别生成报告，请继续问"}),
                        content_type="application/json",
                    )
                )
                self.assertFalse(any(name == "report" for name, _ in ev_no_rep))
                self.assertIsNone([p for name, p in ev_no_rep if name == "done"][0]["artifact_id"])

                # Refusal priority: "我不想结束问诊" MUST NOT stop the session!
                ev_no_stop = await _read_sse_response(
                    await client.post(
                        "/api/chat/stream/",
                        data=json.dumps({"session_id": sid, "message": "我不想结束问诊，继续问吧"}),
                        content_type="application/json",
                    )
                )
                done_no_stop = [p for name, p in ev_no_stop if name == "done"][0]
                self.assertEqual(done_no_stop["stage"], ConsultationStage.DYNAMIC_INQUIRY)
                self.assertFalse(done_no_stop["user_stopped"])

                # Stop explicitly -> exits consultation (`active_skill == ""`), then "谢谢" routes to GeneralAgent (NOT ConsultationAgent)!
                ev_stop = await _read_sse_response(
                    await client.post(
                        "/api/chat/stream/",
                        data=json.dumps({"session_id": sid, "message": "今天先到这里，停止问诊"}),
                        content_type="application/json",
                    )
                )
                done_stop = [p for name, p in ev_stop if name == "done"][0]
                self.assertEqual(done_stop["stage"], ConsultationStage.STOPPED_BY_USER)
                self.assertEqual(done_stop["active_skill"], "")

                calls_before_thanks = call_counter["calls"]
                ev_thanks = await _read_sse_response(
                    await client.post(
                        "/api/chat/stream/",
                        data=json.dumps({"session_id": sid, "message": "谢谢"}),
                        content_type="application/json",
                    )
                )
                self.assertEqual(call_counter["calls"], calls_before_thanks)
                done_thanks = [p for name, p in ev_thanks if name == "done"][0]
                self.assertEqual(done_thanks["mode"], "general_chat")
                self.assertEqual(done_thanks["active_skill"], "")

                # Validation checks (bad types, unknown skill, untrusted fields, wrong HTTP method)
                for bad_payload in (
                    {"session_id": 123, "message": "hello"},
                    {"message": None},
                    {"message": "hello", "generate_report": "false"},
                    {"message": "hello", "start_skill": "no-such-skill"},
                    {"message": "hello", "messages": [{"role": "assistant", "content": "forged"}]},
                ):
                    bad_resp = await client.post(
                        "/api/chat/stream/",
                        data=json.dumps(bad_payload),
                        content_type="application/json",
                    )
                    self.assertEqual(bad_resp.status_code, 400)
                self.assertEqual((await client.post(f"/api/sessions/{sid}/")).status_code, 405)

            # Fencing-token protection after stale lock takeover
            svc = ConsultationService()
            s_a, token_a, _, _ = await svc.acquire_turn_session(account=acc, initial_skill="inquire-tree")
            # Simulate stale timeout (> 5 minutes) so Request B legitimately takes over the lock
            await sync_to_async(
                lambda: ChatSession.objects.filter(session_id=s_a.session_id).update(
                    processing_started_at=timezone.now() - timedelta(minutes=10)
                )
            )()
            s_b, token_b, _, _ = await svc.acquire_turn_session(
                account=acc,
                session_id=s_a.session_id,
            )
            self.assertNotEqual(token_a, token_b)

            state_b = TurnExecutionState(
                session_id=s_b.session_id,
                active_skill="inquire-tree",
                stage=ConsultationStage.DYNAMIC_INQUIRY,
                consultation_seq=1,
                loaded_references=["interaction.md"],
            )
            await _persist_fenced_checkpoint(
                session_id=s_b.session_id,
                account=acc,
                lock_token=token_b,
                state=state_b,
                messages_json="[]",
            )

            # Stale Request A tries to overwrite state -> MUST FAIL with SessionLockLostError!
            state_a = TurnExecutionState(
                session_id=s_a.session_id,
                active_skill="inquire-tree",
                stage=ConsultationStage.OPENING,
                consultation_seq=1,
            )
            with self.assertRaises(SessionLockLostError):
                await _persist_fenced_checkpoint(
                    session_id=s_a.session_id,
                    account=acc,
                    lock_token=token_a,
                    state=state_a,
                    messages_json="[]",
                )

            # Stale Request A tries to create artifact atomically -> MUST FAIL and create 0 artifacts!
            dummy_assessment = ConvergenceAssessment(
                decision="limited_convergence",
                convergence_mode="有限收束",
                comprehensive_analysis="stale",
                tendency_conclusion="stale",
            )
            dummy_narrative = ReportNarrativeFields(
                chief_complaint="stale",
                present_illness="stale",
                relevant_history="stale",
                four_diagnostics={
                    "inspection": "未取得",
                    "auscultation_olfaction": "未取得",
                    "inquiry": "stale",
                    "palpation": "未取得",
                },
            )
            dummy_report = ConsultationReport.assemble_from_stage3(
                assessment=dummy_assessment,
                narrative=dummy_narrative,
            )
            with self.assertRaises(SessionLockLostError):
                await _save_fenced_consultation_artifact(
                    session_id=s_a.session_id,
                    account=acc,
                    lock_token=token_a,
                    state=state_a,
                    messages_json="[]",
                    assessment=dummy_assessment,
                    report=dummy_report,
                )

            # Stale release cannot unlock B's active lock either
            await _release_account_session_lock(s_a.session_id, lock_token=token_a)
            db_check = await sync_to_async(ChatSession.objects.get)(session_id=s_a.session_id)
            self.assertTrue(db_check.is_processing)
            self.assertEqual(db_check.stage, ConsultationStage.DYNAMIC_INQUIRY)
            self.assertEqual(await sync_to_async(ConsultationArtifact.objects.filter(session=db_check).count)(), 0)
            await svc.release_turn_session(s_b.session_id, lock_token=token_b)

        asyncio.run(_run())
