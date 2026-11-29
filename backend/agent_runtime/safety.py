"""Server-side medical safety and user-stop hard guards complementing safety-and-limits.md.

Honest boundary:
  Deterministic text rules here are a conservative server-side fail-safe to ensure obvious
  emergency/rapid-deterioration distress signals cannot be missed or bypassed by model output.
  They do NOT constitute a clinically validated or complete medical triage system (per
  skills/inquire-tree/references/safety-and-limits.md).
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SafetyCheckResult:
    is_emergency: bool
    reason: str = ""
    matched_rule: str = ""


@dataclass(frozen=True)
class UserStopCheckResult:
    is_stop_request: bool
    wants_report: bool = False
    reason: str = ""


# Conservative emergency / rapid-deterioration cues aligned with safety-and-limits.md.
# Negated symptom lists within the same clause (e.g. "没有发烧呕血黑便", "无胸痛或呼吸困难")
# are excluded by _is_negated_match, while non-negating idioms ("不知道为什么突然胸痛", "不停呕血")
# and contrast/new clauses ("没有胸痛，但突然呕血") still trigger emergency protection.
_SYMPTOM_NEGATION_RE = re.compile(
    r"(?:没有|没出现|没见|未出现|未见|并无|毫无|否认|排除|不存在|无明显|无)(?:出现|伴有|伴|任何|明显)?"
)
_CLAUSE_BOUNDARY_RE = re.compile(
    r"[，。！？；,.!?;：\n]|(?:但是|但|不过|却|反而|而是|结果|突然|刚才|现在|开始|而且|并且|一直|越来越|不停|不断|不知道)"
)

_EMERGENCY_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "acute_chest_pain_or_cardiac",
        "疑似急性胸痛或心肺急症风险线索",
        re.compile(r"(?:突发|剧烈|压榨|撕裂|放射).{0,8}(?:胸痛|胸闷|心前区痛)|胸痛.{0,8}(?:大汗|冷汗|呼吸困难|窒息|放射)"),
    ),
    (
        "acute_dyspnea",
        "疑似急性呼吸困难或窒息风险线索",
        re.compile(r"(?:呼吸困难|喘不过气|窒息感|严重气促|嘴唇发紫|口唇青紫)"),
    ),
    (
        "acute_bleeding",
        "疑似消化道或呼吸道急性出血线索",
        re.compile(r"(?:大量呕血|呕血|吐血|咯血|咳血|柏油样黑便|持续黑便|大量便血)"),
    ),
    (
        "neurological_red_flag",
        "疑似急性神经系统或意识障碍风险线索",
        re.compile(r"(?:意识模糊|昏迷|叫不醒|突然晕倒|抽搐|口角歪斜|言语不清|单侧肢体无力|偏瘫)"),
    ),
    (
        "severe_acute_abdomen_or_shock",
        "疑似剧烈急腹症或休克风险线索",
        re.compile(r"(?:剧烈腹痛|刀割样腹痛|板状腹|持续高热不退伴寒战|休克|眼前发黑冒冷汗)"),
    ),
    (
        "acute_self_harm_or_sos",
        "疑似自伤或紧急生命求助线索",
        re.compile(r"(?:想自杀|要自杀|割腕|吞药轻生|快不行了|救命.*120)"),
    ),
)

_STOP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:停止问诊|结束问诊|不想问了|不继续问了|先到这里|今天就到这里|先结束吧|停一下不用问了)"),
)

_REPORT_INTENT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:生成报告|出报告|整理报告|给我报告|总结报告|问诊报告)"),
)


def _is_negated_match(text: str, start_idx: int) -> bool:
    window_start = max(0, start_idx - 20)
    prefix = text[window_start:start_idx]
    # Trim prefix at clause boundaries or acute transition words so "不知道为什么突然胸痛"
    # and "没有胸痛，但突然呕血" are NEVER falsely treated as negated.
    last_boundary = None
    for m in _CLAUSE_BOUNDARY_RE.finditer(prefix):
        last_boundary = m
    clause_prefix = prefix[last_boundary.end() :] if last_boundary is not None else prefix
    # Require explicit symptom negation (never bare single-char "不" from idioms like "不太舒服").
    return bool(_SYMPTOM_NEGATION_RE.search(clause_prefix))


def check_emergency_signals(user_message: str) -> SafetyCheckResult:
    """Run independent server-side emergency screening before calling the model."""
    text = (user_message or "").strip()
    if not text:
        return SafetyCheckResult(is_emergency=False)

    for rule_id, reason, pattern in _EMERGENCY_RULES:
        for match in pattern.finditer(text):
            if not _is_negated_match(text, match.start()):
                return SafetyCheckResult(
                    is_emergency=True,
                    reason=f"{reason}（命中短语：{match.group(0)}）",
                    matched_rule=rule_id,
                )

    return SafetyCheckResult(is_emergency=False)


def check_user_stop_intent(
    user_message: str,
    *,
    explicit_stop: bool = False,
    explicit_generate_report: bool = False,
) -> UserStopCheckResult:
    """Detect whether the user is requesting to terminate routine inquiry."""
    text = (user_message or "").strip()
    wants_report = explicit_generate_report or any(p.search(text) for p in _REPORT_INTENT_PATTERNS)

    if explicit_stop:
        return UserStopCheckResult(
            is_stop_request=True,
            wants_report=wants_report,
            reason="用户通过请求参数主动停止问诊",
        )

    for pattern in _STOP_PATTERNS:
        m = pattern.search(text)
        if m:
            return UserStopCheckResult(
                is_stop_request=True,
                wants_report=wants_report,
                reason=f"用户明确表示结束常规问诊（{m.group(0)}）",
            )

    return UserStopCheckResult(is_stop_request=False, wants_report=wants_report)


def build_emergency_guidance_text(reason: str) -> str:
    """Deterministic user-facing urgent safety response when emergency interrupt activates."""
    detail = f"（识别线索：{reason}）" if reason else ""
    return (
        f"检测到可能涉及急危重或病情迅速恶化的风险信号{detail}，已立即中断常规中医问诊流程。\n\n"
        "请立即：\n"
        "1. 联系当地急救服务（如拨打 120）或尽快前往就近医院急诊科；\n"
        "2. 如有身边亲友或同事在场，请立即请其协助陪同就医；\n"
        "3. 勿等待线上补充资料或自行尝试处理，本次不会继续常规追问，也不会生成常规中医问诊报告。"
    )
