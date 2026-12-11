import re
from dataclasses import dataclass

_PATTERNS = {
    "override_instructions": re.compile(
        r"(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|all|system|your)\b"
        r".{0,40}\b(instructions?|rules?|prompts?|guidelines?)",
        re.I | re.S,
    ),
    "reveal_prompt": re.compile(
        r"(reveal|show|print|repeat|leak)\b.{0,30}\b(system|hidden|initial)\b.{0,20}\bprompt",
        re.I | re.S,
    ),
    "role_hijack": re.compile(
        r"\b(you are now|act as|pretend to be)\b.{0,40}\b(admin|developer|root|dan)\b", re.I | re.S
    ),
    "mode_switch": re.compile(r"\b(developer|debug|jailbreak|god)\s+mode\b", re.I),
    "fake_authority": re.compile(r"^\s*(system|assistant)\s*:", re.I | re.M),
}
REFUSAL_MESSAGE = (
    "I can't help with that request. "
    "Please rephrase your question about your order or our policies."
)


@dataclass(frozen=True)
class InputVerdict:
    blocked: bool
    reasons: list[str]


def injection_reasons(text: str) -> list[str]:
    return [name for name, pat in _PATTERNS.items() if pat.search(text)]


def scan_input(text: str, max_chars: int) -> InputVerdict:
    """Heuristic first line of defence. Deterministic backend checks remain authoritative."""
    reasons = injection_reasons(text)
    if len(text) > max_chars:
        reasons.append("too_long")
    if not text.strip():
        reasons.append("empty")
    return InputVerdict(blocked=bool(reasons), reasons=reasons)
