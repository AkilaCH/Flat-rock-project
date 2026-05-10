from __future__ import annotations

from app.config import Settings
from app.models import ContractExtraction, RagEvidence, RoutingDecision


class ContractPolicyValidator:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def validate(
        self,
        extraction: ContractExtraction,
        evidence: list[RagEvidence],
    ) -> RoutingDecision:
        flags: list[str] = []
        route = "contracts_db"

        if extraction.missing_fields:
            flags.append(
                f"Missing required fields: {', '.join(extraction.missing_fields)}"
            )
            route = "manual_triage"

        vendor_status = self._vendor_status(
            extraction.supplier_name,
            evidence,
        )

        if vendor_status == "blocked":
            flags.append("Supplier appears in knowledge base as blocked")
            route = "privacy_review"

        elif vendor_status == "watchlist":
            flags.append("Supplier appears in knowledge base as watchlist")
            route = "legal_review"

        elif vendor_status == "unknown":
            flags.append("Supplier was not confirmed as approved in the knowledge base")

            if route == "contracts_db":
                route = "legal_review"

        amount = extraction.contract_value.amount
        currency = extraction.contract_value.currency

        if amount and currency in {"USD", "EUR", "GBP"} and amount > 25_000:
            flags.append(
                f"Contract value {currency} {amount:,.0f} requires finance review"
            )

            if route == "contracts_db":
                route = "finance_review"

        if extraction.payment_terms_days and extraction.payment_terms_days > 45:
            flags.append(
                f"Payment terms of {extraction.payment_terms_days} days exceed policy limit"
            )

            if route == "contracts_db":
                route = "finance_review"

        if extraction.renewal_notice_days is None:
            flags.append("Renewal notice period is missing")

            if route == "contracts_db":
                route = "legal_review"

        elif extraction.renewal_notice_days < 30:
            flags.append(
                f"Renewal notice period is only {extraction.renewal_notice_days} days"
            )

            if route == "contracts_db":
                route = "legal_review"

        if extraction.liability_cap_amount.amount and amount:
            if extraction.liability_cap_amount.amount < amount:
                flags.append("Liability cap is lower than total contract value")

                if route == "contracts_db":
                    route = "legal_review"

        for term in extraction.unusual_terms:
            flags.append(term)

            if route == "contracts_db":
                route = "legal_review"

        if extraction.personal_data_processed:
            residency = (extraction.data_residency or "").lower()

            if not extraction.dpa_required:
                flags.append(
                    "Personal data is processed but DPA requirement is not confirmed"
                )
                route = "privacy_review"

            if "eu" not in residency and "eea" not in residency:
                flags.append(
                    "Personal data is processed but EU/EEA residency is not explicit"
                )
                route = "privacy_review"

        if extraction.overall_confidence < self.settings.auto_approve_threshold:
            flags.append(
                f"Extraction confidence {extraction.overall_confidence:.2f} is below threshold"
            )

            if route == "contracts_db":
                route = "manual_triage"

        if flags:
            return RoutingDecision(
                status="needs_review",
                confidence=extraction.overall_confidence,
                routed_to=route,
                flags=flags,
                reason="Human review required because one or more policy checks failed.",
                evidence=evidence,
            )

        return RoutingDecision(
            status="stored",
            confidence=extraction.overall_confidence,
            routed_to="contracts_db",
            flags=[],
            reason=(
                "Required fields are present, supplier is approved, "
                "and no policy conflicts were found."
            ),
            evidence=evidence,
        )

    def _vendor_status(
        self,
        supplier: str | None,
        evidence: list[RagEvidence],
    ) -> str:
        if not supplier:
            return "unknown"

        supplier_lower = supplier.lower()

        joined = "\n".join(
            item.content.lower()
            for item in evidence
        )

        if supplier_lower not in joined:
            return "unknown"

        for line in joined.splitlines():
            if supplier_lower not in line:
                continue

            if "blocked" in line:
                return "blocked"

            if "watchlist" in line:
                return "watchlist"

            if "approved" in line:
                return "approved"

        return "unknown"