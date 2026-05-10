from __future__ import annotations

import json
from typing import Any

import httpx

from app.config import Settings


class LlmError(Exception):
    pass


CONTRACT_SCHEMA_HINT = {
    "document_type": "Vendor contract / service agreement / DPA / other",
    "supplier_name": "legal name of supplier/vendor/service provider",
    "counterparty_name": "customer/client/counterparty",
    "effective_date": "YYYY-MM-DD or null",
    "termination_date": "YYYY-MM-DD or null",
    "contract_value": {
        "amount": 0,
        "currency": "USD/EUR/GBP/LKR/SEK/null",
    },
    "payment_terms_days": "integer or null",
    "governing_law": "country/state or null",
    "renewal_notice_days": "integer or null",
    "liability_cap_amount": {
        "amount": 0,
        "currency": "USD/EUR/GBP/LKR/SEK/null",
    },
    "personal_data_processed": "boolean or null",
    "data_residency": "region or null",
    "confidentiality_clause_present": "boolean or null",
    "dpa_required": "boolean or null",
    "unusual_terms": ["short factual notes"],
    "missing_fields": ["fields you could not find"],
    "field_confidence": {
        "field_name": 0.0,
    },
    "overall_confidence": 0.0,
    "extraction_notes": ["short notes, no legal advice"],
}


class OpenAICompatibleClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.enabled = bool(settings.llm_api_key)

    async def extract_contract_json(self, text: str) -> dict[str, Any]:
        if not self.enabled:
            raise LlmError("LLM_API_KEY is not configured")

        prompt = (
            "Extract contract intake data from the document. Return valid JSON only. "
            "Do not guess; use null and missing_fields when uncertain. Schema:\n"
            f"{json.dumps(CONTRACT_SCHEMA_HINT, indent=2)}\n\n"
            f"Document:\n{text[:18000]}"
        )

        payload = {
            "model": self.settings.llm_model,
            "messages": [
                {
                    "role": "system",
                    "content": "You are a careful contract-intake extraction agent.",
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
            "temperature": 0,
            "response_format": {
                "type": "json_object",
            },
        }

        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
        }

        try:
            async with httpx.AsyncClient(
                timeout=self.settings.llm_timeout_seconds
            ) as client:
                response = await client.post(
                    f"{self.settings.llm_base_url.rstrip('/')}/chat/completions",
                    headers=headers,
                    json=payload,
                )

                response.raise_for_status()

                content = response.json()["choices"][0]["message"]["content"]
                return json.loads(content)

        except Exception as exc:
            raise LlmError(str(exc)) from exc