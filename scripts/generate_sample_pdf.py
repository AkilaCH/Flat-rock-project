from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas


OUT = Path("samples")
OUT.mkdir(exist_ok=True)

SAMPLE_TEXT = """Vendor Services Agreement

Supplier: Northwind Analytics Ltd
Customer: Pears Scandinavia AB
Effective Date: 2026-06-01
Termination Date: 2027-05-31
Contract Value: USD 18,500
Payment Terms: Net 30 days from invoice date.
Governing Law: Sweden
Renewal Notice: Either party may terminate renewal by giving 60 days notice.
Liability Cap: USD 18,500
Confidentiality: Both parties must protect confidential information.
Personal Data: This agreement does not process personal data.
Data Residency: EU / EEA
"""


def write_pdf() -> Path:
    path = OUT / "contract_clean.pdf"

    pdf = canvas.Canvas(
        str(path),
        pagesize=LETTER,
    )

    _, height = LETTER

    text = pdf.beginText(
        72,
        height - 72,
    )

    text.setFont(
        "Helvetica",
        11,
    )

    for line in SAMPLE_TEXT.splitlines():
        text.textLine(line)

    pdf.drawText(text)
    pdf.save()

    return path


if __name__ == "__main__":
    print(write_pdf())