from __future__ import annotations

import re
from datetime import date
from typing import Any

from dateutil import parser as date_parser

from app.llm_client import LlmError, OpenAICompatibleClient
from app.models import ContractExtraction, Money


MONEY_RE = re.compile(
    r"(?P<currency>USD|EUR|GBP|LKR|SEK|\$|€|£)\s*"
    r"(?P<amount>[0-9][0-9,]*(?:\.\d{1,2})?)",
    re.IGNORECASE,
)

DAYS_RE = re.compile(
    r"(?P<days>\d{1,3})\s*(?:calendar\s*)?days",
    re.IGNORECASE,
)

DATE_LABEL_RE = re.compile(
    r"(?P<label>effective date|start date|commencement date|termination date|end date|expiry date)"
    r"\s*[:\-]?\s*"
    r"(?P<value>[A-Za-z0-9, /.-]{6,40})",
    re.IGNORECASE,
)


class ContractExtractor:
    def __init__(self, llm_client: OpenAICompatibleClient) -> None:
        self.llm_client = llm_client

    async def extract(self, text: str) -> ContractExtraction:
        if self.llm_client.enabled:
            try:
                result = await self.llm_client.extract_contract_json(text)
                return self._clean_model(result)
            except LlmError as exc:
                extraction = self._fallback_extract(text)
                extraction.extraction_notes.append(
                    f"LLM failed, deterministic fallback used: {exc}"
                )
                return extraction

        return self._fallback_extract(text)

    def _clean_model(self, data: dict[str, Any]) -> ContractExtraction:
        extraction = ContractExtraction.model_validate(data)

        extraction.missing_fields = sorted(
            set(extraction.missing_fields + self._missing_required(extraction))
        )

        extraction.overall_confidence = max(
            0.0,
            min(1.0, extraction.overall_confidence),
        )

        if not extraction.field_confidence:
            extraction.field_confidence = self._field_confidence(extraction)

        return extraction

    def _fallback_extract(self, text: str) -> ContractExtraction:
        clean = " ".join(text.split())
        lower = clean.lower()

        supplier = self._labeled_value(
            text,
            ["supplier", "vendor", "service provider"],
        )

        counterparty = self._labeled_value(
            text,
            ["customer", "counterparty", "client"],
        )

        dates = self._extract_dates(text)

        value_text = self._labeled_value(
            text,
            ["contract value", "total contract value", "value"],
        )

        value_match = MONEY_RE.search(value_text or "") or MONEY_RE.search(clean)
        contract_value = self._money_from_match(value_match) if value_match else Money()

        liability_text = self._labeled_value(
            text,
            ["liability cap", "cap on liability"],
        )

        liability_match = MONEY_RE.search(liability_text or "")
        liability_cap = (
            self._money_from_match(liability_match)
            if liability_match
            else Money()
        )

        payment_text = self._labeled_value(
            text,
            ["payment terms", "payment", "invoice terms"],
        )

        renewal_text = self._labeled_value(
            text,
            ["renewal notice", "renewal", "termination notice"],
        )

        governing_law = self._labeled_value(text, ["governing law"])

        data_residency = self._labeled_value(
            text,
            ["data residency", "hosting region"],
        )

        personal_data = None

        if "no personal data" in lower or "does not process personal data" in lower:
            personal_data = False
        elif any(
            term in lower
            for term in [
                "personal data",
                "pii",
                "patient data",
                "customer data",
                "health records",
            ]
        ):
            personal_data = True

        confidentiality = None

        if any(term in lower for term in ["confidential", "non-disclosure", "nda"]):
            confidentiality = True

        unusual_terms = []

        if "automatic renewal" in lower or "auto-renew" in lower:
            unusual_terms.append("Automatic renewal clause detected")

        if "unlimited liability" in lower:
            unusual_terms.append("Unlimited liability wording detected")

        if "non-refundable" in lower:
            unusual_terms.append("Non-refundable payment term detected")

        extraction = ContractExtraction(
            document_type=(
                "Vendor contract"
                if any(word in lower for word in ["agreement", "contract", "service order"])
                else None
            ),
            supplier_name=self._tidy(supplier),
            counterparty_name=self._tidy(counterparty),
            effective_date=dates.get("effective_date"),
            termination_date=dates.get("termination_date"),
            contract_value=contract_value,
            payment_terms_days=(
                self._days_from_text(payment_text)
                or self._extract_days_near(clean, ["payment", "invoice", "net"])
            ),
            governing_law=self._tidy(governing_law),
            renewal_notice_days=(
                self._days_from_text(renewal_text)
                or self._extract_days_near(clean, ["renewal", "notice", "terminate"])
            ),
            liability_cap_amount=liability_cap,
            personal_data_processed=personal_data,
            data_residency=self._tidy(data_residency),
            confidentiality_clause_present=confidentiality,
            dpa_required=True if personal_data else None,
            unusual_terms=unusual_terms,
        )

        extraction.missing_fields = self._missing_required(extraction)
        extraction.field_confidence = self._field_confidence(extraction)

        extraction.overall_confidence = round(
            sum(extraction.field_confidence.values()) / len(extraction.field_confidence),
            2,
        )

        extraction.extraction_notes.append(
            "Deterministic fallback extractor used. Configure LLM_API_KEY for stronger extraction."
        )

        return extraction

    def _labeled_value(self, text: str, labels: list[str]) -> str | None:
        label_pattern = "|".join(re.escape(label) for label in labels)

        pattern = re.compile(
            rf"^\s*(?:{label_pattern})\s*[:\-]\s*(.+?)\s*$",
            re.IGNORECASE | re.MULTILINE,
        )

        match = pattern.search(text)

        if not match:
            return None

        return match.group(1).strip(" .;,-")

    def _extract_dates(self, text: str) -> dict[str, str]:
        dates: dict[str, str] = {}

        for match in DATE_LABEL_RE.finditer(text):
            label = match.group("label").lower()
            parsed = self._parse_date(match.group("value"))

            if not parsed:
                continue

            if label in {"effective date", "start date", "commencement date"}:
                dates["effective_date"] = parsed

            elif label in {"termination date", "end date", "expiry date"}:
                dates["termination_date"] = parsed

        return dates

    def _parse_date(self, raw: str) -> str | None:
        try:
            parsed = date_parser.parse(raw, fuzzy=True).date()
        except (ValueError, OverflowError):
            return None

        if parsed.year < 1990 or parsed.year > date.today().year + 20:
            return None

        return parsed.isoformat()

    def _days_from_text(self, value: str | None) -> int | None:
        if not value:
            return None

        match = DAYS_RE.search(value)

        return int(match.group("days")) if match else None

    def _extract_days_near(self, text: str, hints: list[str]) -> int | None:
        for match in DAYS_RE.finditer(text):
            window = text[
                max(0, match.start() - 90) : match.end() + 90
            ].lower()

            if any(hint in window for hint in hints):
                return int(match.group("days"))

        return None

    def _money_from_match(self, match: re.Match[str]) -> Money:
        currency = match.group("currency").upper()

        currency = {
            "$": "USD",
            "€": "EUR",
            "£": "GBP",
        }.get(currency, currency)

        amount = float(match.group("amount").replace(",", ""))

        return Money(
            amount=amount,
            currency=currency,
        )

    def _missing_required(self, extraction: ContractExtraction) -> list[str]:
        required = {
            "supplier_name": extraction.supplier_name,
            "effective_date": extraction.effective_date,
            "contract_value.amount": extraction.contract_value.amount,
            "payment_terms_days": extraction.payment_terms_days,
            "governing_law": extraction.governing_law,
        }

        return [
            name
            for name, value in required.items()
            if value in (None, "")
        ]

    def _field_confidence(self, extraction: ContractExtraction) -> dict[str, float]:
        return {
            "supplier_name": 0.90 if extraction.supplier_name else 0.0,
            "effective_date": 0.88 if extraction.effective_date else 0.0,
            "contract_value": 0.86 if extraction.contract_value.amount else 0.0,
            "payment_terms_days": 0.80 if extraction.payment_terms_days else 0.0,
            "governing_law": 0.78 if extraction.governing_law else 0.0,
            "personal_data_processed": (
                0.70 if extraction.personal_data_processed is not None else 0.25
            ),
        }

    def _tidy(self, value: str | None) -> str | None:
        if not value:
            return None

        return value.strip(" .;,-")