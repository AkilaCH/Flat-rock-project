from __future__ import annotations

from pathlib import Path

import httpx


API_URL = "http://localhost:8000/webhooks/email"

SAMPLES = [
    Path("samples/contract_clean.txt"),
    Path("samples/contract_ambiguous.csv"),
    Path("samples/contract_blocked_vendor.txt"),
]


def main() -> None:
    for path in SAMPLES:
        with path.open("rb") as file:
            response = httpx.post(
                API_URL,
                data={
                    "from_email": "legal.ops@example.com",
                    "subject": f"Contract review request: {path.name}",
                },
                files={
                    "files": (
                        path.name,
                        file,
                        _content_type(path),
                    )
                },
                timeout=60,
            )

        response.raise_for_status()

        print(f"\n=== {path.name} ===")
        print(response.text)


def _content_type(path: Path) -> str:
    if path.suffix == ".csv":
        return "text/csv"

    if path.suffix == ".pdf":
        return "application/pdf"

    return "text/plain"


if __name__ == "__main__":
    main()