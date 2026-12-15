"""Deterministic offline fallback used when the configured LLM provider is unavailable.

The normal path always tries the configured provider first. This module only keeps the
workspace usable when that provider rejects a request (quota, outage, missing SDK) by
extracting facts that are explicitly present in the submitted text and by matching them
against the project's indexed contract and BOQ. It never invents fields, quantities,
clause IDs, or BOQ IDs.
"""

from __future__ import annotations

import re
from typing import Any

from app.agents.scope_agent import ScopeAgent
from app.domain.enums import EvidenceStatus, InstructionForm, InputModality, ScopeLabel
from app.domain.models import InstructionRecord, ScopeAssessment

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

_QUANTITY_RE = re.compile(
    r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*"
    r"(m2|m²|m3|m³|sqm|sq\.?\s?m|square\s+met(?:er|re)s?|"
    r"cubic\s+met(?:er|re)s?|linear\s+met(?:er|re)s?|met(?:er|re)s?|"
    r"tons?|tonnes?|kg|pcs?|pieces?|units?|no\.?|"
    r"م2|م٣|م3|متر|أمتار|طن|كجم|قطعة|عدد)",
    re.IGNORECASE,
)

_LOCATION_RE = re.compile(
    r"(?i)\b(?:at|in|inside|within|on)\s+(?:the\s+)?"
    r"((?:block|building|floor|zone|basement|roof|apartment|unit|room|site|area|"
    r"lobby|entrance|staircase|kitchen|bathroom|corridor|facade)[\w\s,/#\-]{0,70})"
)
_ARABIC_LOCATION_RE = re.compile(
    r"(?:في|بـ|ب)\s+(?:ال)?"
    r"((?:بلوك|مبنى|دور|منطقة|قبو|سطح|شقة|وحدة|غرفة|موقع|مدخل|سلم|مطبخ|حمام|واجهة)"
    r"[^،؛.,;!?\n]{0,70})"
)

_REQUESTER_RE = re.compile(
    r"\b(?:Engineer|Eng\.?|Mr\.?|Mrs\.?|Ms\.?|Dr\.?)\s+"
    r"([A-Z][a-zA-Z'’\-]+(?:\s+[A-Z][a-zA-Z'’\-]+){0,2})"
)
_REQUESTER_BY_RE = re.compile(
    r"(?i)\b(?:requested by|instructed by|issued by|from)\s+"
    r"([A-Z][a-zA-Z'’\-]+(?:\s+[A-Z][a-zA-Z'’\-]+){0,2})"
)
_ARABIC_REQUESTER_RE = re.compile(
    r"(?:المهندس|مهندس|م\.)\s*"
    r"([\u0600-\u06FF]+(?:\s+(?!(?:طلب|طلبت|قال|قالت|أمر|محتاج|محتاجين|عايز|عاوز|يريد|"
    r"مطلوب|إضافة|اضافة|تم|سيتم|هو|هي)\s)[\u0600-\u06FF]+){0,2})"
)
# Zero installed quantity is stated in words rather than digits in Arabic site notes.
_ZERO_INSTALLED_RE = re.compile(
    r"(?:المنفذ(?:ة|ه)?|تم\s+تنفيذ|installed|executed|completed)"
    r"[^\d\u0660-\u0669]{0,25}"
    r"(?:صفر|زيرو|none|zero|0(?![\d.,]))",
    re.IGNORECASE,
)

_WRITTEN_TERMS = (
    "written", "in writing", "email", "e-mail", "letter", "memo", "site instruction sheet",
    "whatsapp message", "text message", "مكتوب", "خطاب", "إيميل", "بريد",
)
_VERBAL_TERMS = (
    "verbal", "verbally", "orally", "by phone", "phone call", "called", "said",
    "site meeting", "شفهي", "شفهياً", "هاتف", "تليفون", "قال", "مكالمة",
)
_NO_WRITTEN_RE = re.compile(r"(?i)\b(?:no|without|not any|not)\s+written\b|بدون\s+(?:خطاب|كتابة)")
_ADDITIONAL_TERMS = (
    "add", "additional", "extra", "new", "increase", "extend", "extension", "upgrade",
    "modify", "relocate", "supply and install", "إضافة", "إضافي", "زيادة", "تمديد",
    "تعديل", "نقل", "توريد وتركيب",
)
_WITHIN_TERMS = (
    "repair", "rework", "rectify", "replace", "reinstate", "defect", "fix", "maintenance",
    "إصلاح", "صيانة", "إعادة", "ترميم", "معالجة", "عيوب",
)

_ENGLISH_TRADE_HINTS = {
    "blockwork": ("blockwork", "masonry", "طوب", "بلوك"),
    "plastering": ("plaster", "plastering", "محارة", "بياض", "لياسة"),
    "painting": ("paint", "painting", "دهان"),
    "tiling": ("tile", "tiling", "ceramic", "porcelain", "سيراميك", "بلاط"),
    "waterproofing": ("waterproof", "membrane", "عزل"),
    "concrete": ("concrete", "خرسانة"),
    "reinforcement": ("reinforcement", "rebar", "steel", "حديد", "تسليح"),
    "plumbing": ("plumbing", "pipe", "drain", "سباكة", "مواسير"),
    "electrical": ("electrical", "wiring", "cable", "كهرباء", "كابلات"),
    "hvac": ("hvac", "duct", "air conditioning", "تكييف"),
    "doors": ("door", "doors", "أبواب", "باب"),
    "windows": ("window", "windows", "شبابيك", "نوافذ"),
    "excavation": ("excavation", "excavate", "حفر"),
}

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "shall", "will", "was", "were",
    "are", "has", "have", "been", "into", "over", "under", "all", "any", "each", "site",
    "work", "works", "complete", "completed", "provide", "provided", "including", "using",
})


def _latin_digits(text: str) -> str:
    return str(text).translate(_ARABIC_DIGITS)


def _clean_phrase(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", value).strip(" \t\r\n.,;:-")
    return cleaned[:240]


def _first_sentence(text: str) -> str:
    for sentence in re.split(r"[.!?؟\n]+", text):
        candidate = sentence.strip()
        if len(candidate.split()) >= 3:
            return _clean_phrase(candidate)
    return _clean_phrase(text)


def _strip_politeness(text: str) -> str:
    return re.sub(
        r"(?i)^(?:please|pls|kindly|can you|could you|would you|الرجاء|من فضلك|لو سمحت)[\s,:-]+",
        "",
        text,
    ).strip()


def _english_trade_hint(text: str) -> str:
    lowered = text.casefold()
    for canonical, terms in _ENGLISH_TRADE_HINTS.items():
        if any(term in lowered for term in terms):
            return canonical
    return ""


def _trade_term_present(hint: str, text: str) -> bool:
    lowered = text.casefold()
    return any(term in lowered for term in _ENGLISH_TRADE_HINTS.get(hint, ()))


def _quantity_matches(text: str) -> list[tuple[float, str, str]]:
    matches: list[tuple[float, str, str]] = []
    for match in _QUANTITY_RE.finditer(_latin_digits(text)):
        raw_value, raw_unit = match.group(1), match.group(2)
        try:
            value = float(raw_value.replace(",", "."))
        except ValueError:
            continue
        context = text[max(0, match.start() - 70): match.end() + 30].casefold()
        if any(term in context for term in ("installed", "completed", "executed", "done", "منفذ", "تم تنفيذ", "مركب")):
            role = "installed"
        elif any(term in context for term in ("add", "additional", "requested", "required", "need", "supply", "إضافة", "مطلوب", "توريد")):
            role = "requested"
        else:
            role = "requested"
        matches.append((value, raw_unit.casefold(), role))
    if not any(role == "installed" for _value, _unit, role in matches) and _ZERO_INSTALLED_RE.search(text):
        matches.append((0.0, "unit", "installed"))
    return matches


def _extract_location(text: str) -> str:
    generic = {"site", "the site", "area", "the area", "block", "building", "floor"}
    for pattern in (_LOCATION_RE, _ARABIC_LOCATION_RE):
        match = pattern.search(text)
        if match:
            candidate = _clean_phrase(match.group(1))
            if candidate.casefold() in generic:
                continue
            return candidate
    return ""


def _extract_requester(text: str) -> str:
    for pattern in (_REQUESTER_RE, _REQUESTER_BY_RE, _ARABIC_REQUESTER_RE):
        match = pattern.search(text)
        if match:
            full = match.group(0).strip()
            return _clean_phrase(full)
    return ""


def _extract_form(text: str) -> InstructionForm:
    lowered = text.casefold()
    has_written = any(term in lowered for term in _WRITTEN_TERMS)
    has_verbal = any(term in lowered for term in _VERBAL_TERMS)
    if has_written and _NO_WRITTEN_RE.search(text):
        has_written = False
    if has_written:
        return InstructionForm.WRITTEN
    if has_verbal:
        return InstructionForm.VERBAL
    return InstructionForm.UNKNOWN


def deterministic_extract(text: str, modality: InputModality = InputModality.TEXT) -> InstructionRecord:
    """Extract only facts that are explicitly present in the supplied text.

    Missing facts are recorded as placeholders with zero confidence so the existing
    Coordinator routes the case to NEEDS_INFO instead of guessing.
    """
    normalized = re.sub(r"\s+", " ", _latin_digits(text)).strip()
    work = _strip_politeness(_first_sentence(normalized)) or "Not specified"
    work = work[:1].upper() + work[1:] if work else work
    location = _extract_location(normalized) or "Unknown"
    trade_source = work.replace(location, "") if location != "Unknown" else work
    trade_hint = _english_trade_hint(trade_source)
    if trade_hint and not _trade_term_present(trade_hint, work) and re.search(r"[A-Za-z]", work):
        work = f"{trade_hint.capitalize()}: {work}"

    quantities = _quantity_matches(normalized)
    requested_quantity = next((value for value, _unit, role in quantities if role == "requested"), None)
    installed_quantity = next((value for value, _unit, role in quantities if role == "installed"), None)
    # A single explicit quantity with no installed/completed context is the requested quantity.
    if installed_quantity is None and requested_quantity is not None and "installed" in normalized.casefold():
        installed_quantity = requested_quantity

    requester = _extract_requester(normalized) or "Unknown"
    form = _extract_form(normalized)

    confidences: dict[str, float] = {
        "work": 0.85 if work != "Not specified" else 0.0,
        "requested_quantity": 0.9 if requested_quantity is not None else 0.0,
        "installed_quantity": 0.9 if installed_quantity is not None else 0.0,
        "location": 0.85 if location != "Unknown" else 0.0,
        "requester": 0.9 if requester != "Unknown" else 0.0,
        "form": 0.9 if form is not InstructionForm.UNKNOWN else 0.0,
    }
    missing_fields = [
        field for field, confidence in confidences.items()
        if confidence < 0.75
    ]
    return InstructionRecord(
        work=work,
        requested_quantity=requested_quantity,
        installed_quantity=installed_quantity,
        location=location,
        requester=requester,
        form=form,
        field_confidences=confidences,
        missing_fields=missing_fields,
    )


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z\u0600-\u06FF]{3,}", text.casefold())
    return {word for word in words if word not in _STOPWORDS}


def _overlap_score(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / max(1, len(left))


def _project_context(repository, project_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    clauses = repository.connection.execute(
        "SELECT payload FROM clauses WHERE project_id = ? ORDER BY clause_id", (project_id,)
    ).fetchall()
    boq_items = repository.connection.execute(
        "SELECT payload FROM boq_items WHERE project_id = ? ORDER BY item_code", (project_id,)
    ).fetchall()
    import json

    return (
        [json.loads(row["payload"]) for row in clauses],
        [json.loads(row["payload"]) for row in boq_items],
    )


def deterministic_assess(
    repository,
    project_id: str,
    case_id: str,
    instruction: InstructionRecord,
) -> tuple[ScopeAssessment, list]:
    """Assess scope offline by matching only indexed clause and BOQ IDs."""
    clauses, boq_items = _project_context(repository, project_id)
    instruction_tokens = _tokens(instruction.work)
    trade_hint = _english_trade_hint(instruction.work.replace(instruction.location, ""))

    best_item: dict[str, Any] | None = None
    best_item_score = 0.0
    for item in boq_items:
        score = _overlap_score(instruction_tokens, _tokens(item.get("description", "")))
        if trade_hint and trade_hint in item.get("description", "").casefold():
            score += 0.25
        if score > best_item_score:
            best_item, best_item_score = item, score

    cited_boq_ids: list[str] = []
    if best_item is not None and best_item_score >= 0.2:
        cited_boq_ids = [str(best_item["item_code"])]

    clause_scores: list[tuple[float, dict[str, Any]]] = []
    for clause in clauses:
        title_lower = clause.get("title", "").casefold()
        text_lower = clause.get("text", "").casefold()
        score = _overlap_score(instruction_tokens, _tokens(f"{title_lower} {text_lower}"))
        if trade_hint:
            if trade_hint in title_lower:
                score += 0.3
            elif trade_hint in text_lower:
                score += 0.15
        clause_scores.append((score, clause))
    clause_scores.sort(key=lambda pair: pair[0], reverse=True)
    cited_clause_ids = [
        str(clause["clause_id"])
        for score, clause in clause_scores[:2]
        if score >= 0.2
    ]

    lowered = instruction.work.casefold()
    if any(term in lowered for term in _ADDITIONAL_TERMS):
        label = ScopeLabel.POSSIBLY_ADDITIONAL
        confidence = 0.82 if cited_boq_ids else 0.62
    elif any(term in lowered for term in _WITHIN_TERMS):
        label = ScopeLabel.WITHIN_SCOPE
        confidence = 0.82 if cited_boq_ids else 0.55
    elif cited_boq_ids:
        label = ScopeLabel.POSSIBLY_ADDITIONAL
        confidence = 0.7
    else:
        label = ScopeLabel.INSUFFICIENT_INFO
        confidence = 0.35

    conflicts = ScopeAgent._find_quantity_conflicts(clauses, boq_items)
    conflict_detected = bool(conflicts)
    conflict_summary = None
    if conflicts:
        clause, item, contract_quantity = conflicts[0]
        cited_clause_ids = list(dict.fromkeys([*cited_clause_ids, str(clause["clause_id"])]))
        cited_boq_ids = list(dict.fromkeys([*cited_boq_ids, str(item["item_code"])]))
        label = ScopeLabel.AMBIGUOUS
        confidence = 0.8
        conflict_summary = (
            f"Contract quantity {contract_quantity:g} conflicts with BOQ quantity "
            f"{item['quantity']:g}."
        )

    if conflict_detected:
        rationale = (
            "Offline deterministic assessment (AI provider unavailable): indexed contract and "
            f"BOQ sources conflict. {conflict_summary}"
        )
    elif cited_boq_ids:
        rationale = (
            "Offline deterministic assessment (AI provider unavailable): matched the instruction "
            f"to BOQ item {', '.join(cited_boq_ids)}"
            + (f" and clause {', '.join(cited_clause_ids)}" if cited_clause_ids else "")
            + " using explicit keywords and quantities in the submitted text."
        )
    else:
        rationale = (
            "Offline deterministic assessment (AI provider unavailable): no reliable contract "
            "clause or BOQ item matched the submitted text, so no IDs were cited. Manual QS "
            "review is required."
        )

    assessment = ScopeAssessment(
        scope_label=label,
        confidence=confidence,
        rationale=rationale,
        conflict_detected=conflict_detected,
        conflict_summary=conflict_summary,
        zero_match=not cited_boq_ids,
        cited_clause_ids=cited_clause_ids,
        cited_boq_ids=cited_boq_ids,
    )
    evidence = ScopeAgent._build_evidence(case_id, instruction, clauses, cited_clause_ids)
    return assessment, evidence
