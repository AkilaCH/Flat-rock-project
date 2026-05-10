from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class EmailMeta(BaseModel):
    from_email: str = "unknown@example.com"
    subject: str = "No subject"
    received_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class JsonAttachment(BaseModel):
    filename: str
    content_type: str = "application/octet-stream"
    content_base64: str


class EmailWebhookPayload(BaseModel):
    from_email: str = "unknown@example.com"
    subject: str = "No subject"
    attachments: list[JsonAttachment]


class Money(BaseModel):
    amount: float | None = None
    currency: str | None = None


class ContractExtraction(BaseModel):
    document_type: str | None = None
    supplier_name: str | None = None
    counterparty_name: str | None = None
    effective_date: str | None = None
    termination_date: str | None = None
    contract_value: Money = Field(default_factory=Money)
    payment_terms_days: int | None = None
    governing_law: str | None = None
    renewal_notice_days: int | None = None
    liability_cap_amount: Money = Field(default_factory=Money)
    personal_data_processed: bool | None = None
    data_residency: str | None = None
    confidentiality_clause_present: bool | None = None
    dpa_required: bool | None = None
    unusual_terms: list[str] = Field(default_factory=list)

    missing_fields: list[str] = Field(default_factory=list)
    field_confidence: dict[str, float] = Field(default_factory=dict)
    overall_confidence: float = 0.0
    extraction_notes: list[str] = Field(default_factory=list)


class RagEvidence(BaseModel):
    source: str
    content: str
    score: float


class RoutingDecision(BaseModel):
    status: Literal["stored", "needs_review", "rejected"]
    confidence: float
    routed_to: Literal[
        "contracts_db",
        "legal_review",
        "finance_review",
        "privacy_review",
        "manual_triage",
    ]
    flags: list[str] = Field(default_factory=list)
    reason: str
    evidence: list[RagEvidence] = Field(default_factory=list)


class ProcessingResult(BaseModel):
    document_id: int | None = None
    filename: str
    status: str
    extraction: ContractExtraction | None = None
    decision: RoutingDecision | None = None
    error: str | None = None


class StoredDocument(BaseModel):
    id: int
    filename: str
    source_email: str
    subject: str
    status: str
    created_at: str
    extracted_json: dict[str, Any]
    decision_json: dict[str, Any]