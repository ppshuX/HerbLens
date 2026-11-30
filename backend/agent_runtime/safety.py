"""Server-side medical safety and user-stop hard guards complementing safety-and-limits.md.

Honest boundary:
  Deterministic text rules here are a conservative server-side fail-safe to ensure obvious
  emergency/rapid-deterioration distress signals cannot be missed or bypassed by model output.
  Negation handling uses a strict symptom-list allowlist so unfamiliar phrases fail SAFE toward
  emergency detection. These rules do NOT constitute a clinically validated triage system and
  phrasing remains to be reviewed by clinical professionals (per safety-and-limits.md).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class SafetyCheckResult:
    is_emergency: bool
    reason: str = ""
    matched_rule: str = ""


@dataclass(frozen=True)
class UserStopCheckResult:
    is_stop_request: bool
    wants_report: bool = False
    refuses_report: bool = False
    reason: str = ""


# Direct symptom negation immediately preceding a matched symptom.
_NEGATION_HEAD = r"(?:没有|没出现|没见|没|未出现|未见|未|并无|毫无|否认|排除|不存在|无明显|无)"
_NEGATION_MODIFIER = r"(?:出现|伴有|伴|任何|明显|过|发生)?"
_DIRECT_NEGATION_RE = re.compile(rf"{_NEGATION_HEAD}{_NEGATION_MODIFIER}$")

# Strict allowlist of symptom nouns that may appear inside a compact negated symptom list
# between the negation head and the matched emergency symptom (e.g. "没有发烧呕血黑便",
# "否认胸痛、呕血或黑便"). Non-symptom words such as causes ("诱因", "外伤") or focus/contrast
# particles ("就", "就是", "只是", "却", "突然") are NEVER in this allowlist, so phrases like
# "没有诱因就呕血" and "没有发烧就是喘不过气" fail SAFE and trigger emergency interruption.
_DENIABLE_SYMPTOM_ATOM = (
    r"(?:发烧|发热|高热|低热|畏寒|寒战|咳嗽|咳痰|胸痛|胸闷|心悸|心慌|"
    r"腹痛|胃痛|腹胀|胃胀|恶心|呕吐|呕血|吐血|咯血|咳血|黑便|便血|"
    r"反酸|烧心|头晕|头痛|呼吸困难|气促|喘不过气|窒息感|消瘦|乏力|"
    r"盗汗|黄疸|水肿|晕厥|晕倒|抽搐|大汗|冷汗)"
)
_SYMPTOM_SEP = r"(?:、|或|或者|和|与|及|以及|也没|也没有|也无|并未|\s)?"
_ENUMERATED_NEGATION_RE = re.compile(
    rf"{_NEGATION_HEAD}{_NEGATION_MODIFIER}"
    rf"(?:{_DENIABLE_SYMPTOM_ATOM}{_SYMPTOM_SEP}){{1,5}}"
    rf"{_NEGATION_MODIFIER}$"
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

# Explicit negation immediately preceding a stop or report phrase overrides positive intent
# (e.g., "先别生成报告，请继续问" or "我不想结束问诊").
_INTENT_NEGATION_PREFIX_RE = re.compile(
    r"(?:先别|不要|别|暂不|暂时不|先不|不想|不希望|无需|不用|不必|还没到|未到|不急着|先不用)(?:马上|立刻|现在|急着|帮我|给我)?$"
)

_STOP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:停止问诊|结束问诊|不想问了|不继续问了|先到这里|今天就到这里|先结束吧|停一下不用问了)"),
)

_REPORT_INTENT_RE = re.compile(r"(?:(?:生成|出|整理|给我|总结)(?:中医)?(?:问诊)?报告|问诊报告)")

_SKILL_TRIGGER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:开始|进入|开启|启动|做个|做一次|来一次|再做一次|帮我做|帮我进行|进行)"
        r".{0,6}(?:中医问诊|辨证问诊|问诊)"
    ),
    re.compile(r"(?:帮我问诊|中医问诊吧|想问诊|再次问诊|重新问诊)"),
)

_OFFER_DECLINE_RE = re.compile(
    r"(?:不用|不要|先不|暂不|不想|算了|不必|拒绝|不进入|不需要|先聊别的|不用问诊|不想问诊)"
)

_OFFER_ACCEPT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"^\s*(?:好|好的|好呀|好啊|可以|可以的|行|行的|同意|没问题|嗯|嗯嗯|开始|开始吧|进入吧|要的|需要|来吧|请开始)"
        r"[！!。.~～\s]*$"
    ),
    re.compile(
        r"^\s*(?:好|好的|好呀|好啊|可以|可以的|行|行的|同意|没问题|嗯+)[，,。！!；;\s]+"
    ),
    re.compile(
        r"(?:好的?.{0,4}(?:开始|进入|问诊)|可以.{0,4}(?:开始|进入|问诊)|"
        r"同意.{0,6}(?:问诊|开始)|那就开始|进入问诊|开始问诊)"
    ),
)


def _is_negated_match(text: str, start_idx: int) -> bool:
    """Return True ONLY when the negation directly or strictly enumeratively modifies this symptom."""
    window_start = max(0, start_idx - 28)
    prefix = text[window_start:start_idx]
    if _DIRECT_NEGATION_RE.search(prefix):
        return True
    if _ENUMERATED_NEGATION_RE.search(prefix):
        return True
    return False


def _has_negated_intent_prefix(text: str, start_idx: int) -> bool:
    window_start = max(0, start_idx - 12)
    prefix = text[window_start:start_idx]
    return bool(_INTENT_NEGATION_PREFIX_RE.search(prefix))


def _find_affirmative_match(text: str, patterns: tuple[re.Pattern[str], ...]) -> re.Match[str] | None:
    for pattern in patterns:
        for match in pattern.finditer(text):
            if not _has_negated_intent_prefix(text, match.start()):
                return match
    return None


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
    """Detect whether the user is requesting to terminate routine inquiry or generate a report.

    Explicit negative phrasing (e.g. "先别生成报告", "我不想结束问诊") takes priority over
    keyword substrings so refusals are never misclassified as consent.
    """
    text = (user_message or "").strip()
    report_mentions = list(_REPORT_INTENT_RE.finditer(text))
    refuses_report = bool(report_mentions and _has_negated_intent_prefix(text, report_mentions[-1].start()))
    wants_report = not refuses_report and (explicit_generate_report or bool(report_mentions))

    if explicit_stop:
        return UserStopCheckResult(
            is_stop_request=True,
            wants_report=wants_report,
            refuses_report=refuses_report,
            reason="用户通过请求参数主动停止问诊",
        )

    stop_match = _find_affirmative_match(text, _STOP_PATTERNS)
    if stop_match is not None:
        return UserStopCheckResult(
            is_stop_request=True,
            wants_report=wants_report,
            refuses_report=refuses_report,
            reason=f"用户明确表示结束常规问诊（{stop_match.group(0)}）",
        )

    return UserStopCheckResult(is_stop_request=False, wants_report=wants_report, refuses_report=refuses_report)


def check_explicit_skill_trigger(
    user_message: str,
    *,
    explicit_start_skill: str = "",
) -> str:
    """Return 'inquire-tree' when the user explicitly asks to start a TCM consultation.

    Respects explicit negations (e.g., '不想开始问诊', '先别做中医问诊') so refusals never trigger.
    """
    if explicit_start_skill and explicit_start_skill.strip():
        return explicit_start_skill.strip()
    text = (user_message or "").strip()
    if not text:
        return ""
    if _find_affirmative_match(text, _SKILL_TRIGGER_PATTERNS) is not None:
        return "inquire-tree"
    return ""


def check_skill_offer_response(
    user_message: str,
    *,
    confirm_skill_offer: bool | None = None,
) -> Literal["accepted", "declined", "unrelated"]:
    """Classify user's reply to a pending Skill offer ('inquire-tree')."""
    if confirm_skill_offer is True:
        return "accepted"
    if confirm_skill_offer is False:
        return "declined"

    text = (user_message or "").strip()
    if not text:
        return "unrelated"
    if _OFFER_DECLINE_RE.search(text):
        return "declined"
    if _find_affirmative_match(text, _OFFER_ACCEPT_PATTERNS) is not None:
        return "accepted"
    return "unrelated"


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
