"""Generate the synthetic PDF documents in the knowledge base.

The PDFs exist so the demo exercises the real PDF ingestion path (pypdf text
extraction with page numbers). Content is fictional and reproducible: running
this script twice produces the same text.

Usage:  python scripts/generate_pdfs.py
"""

from pathlib import Path

from fpdf import FPDF

OUT_DIR = Path(__file__).resolve().parents[1] / "knowledge_base" / "source"

BANNER = (
    "FICTIONAL DOCUMENT - Anggerik Bank (a fictional institution). Created for the "
    "BankAssist AI demonstration. Not the policy of any real financial institution."
)

DOCUMENTS = {
    "business-email-compromise-advisory.pdf": {
        "title": "Business Email Compromise (BEC) Advisory",
        "meta": "Document ID: AB-FO-ADV-031 | Version 1.1 | Owner: Fraud Operations Department",
        "pages": [
            [
                ("1. What is business email compromise?",
                 "Business email compromise (BEC) is a fraud in which a criminal impersonates a "
                 "supplier, a company director or another trusted party by email, and persuades "
                 "the victim company to send a payment to an account controlled by the criminal. "
                 "BEC usually does not involve malware. It relies on social engineering and on "
                 "look-alike or compromised email accounts."),
                ("2. Common BEC scenarios",
                 "Supplier invoice fraud: the criminal tells the company that a supplier has changed "
                 "its bank account and asks for future invoices to be paid to the new account. "
                 "CEO fraud: the criminal pretends to be a director and asks the finance team to make "
                 "an urgent and confidential transfer. Payroll diversion: the criminal pretends to be "
                 "an employee and asks HR to change the employee's salary account."),
                ("3. Warning signs",
                 "Staff should look for a request to change beneficiary bank details, a sender email "
                 "domain that differs slightly from the genuine domain, unusual urgency, requests for "
                 "secrecy, and a new beneficiary account held in a different country or in a personal "
                 "name rather than the supplier's company name."),
            ],
            [
                ("4. Required actions for Anggerik Bank staff",
                 "When a corporate customer reports a suspected BEC payment, the Fraud Analyst logs "
                 "the case as severity S1 if funds have already been transferred, or S2 if no funds "
                 "have been lost. The analyst must send a fund recall request to the beneficiary bank "
                 "within 30 minutes of confirming the fraudulent transfer, and must record every "
                 "recovery attempt in the case log."),
                ("5. Advice to give corporate customers",
                 "Customers should verify any change of supplier bank details by calling the supplier "
                 "on a known telephone number, never on a number provided in the email. Customers "
                 "should enable dual authorisation in AB BizConnect so that every payment needs a maker "
                 "and an authoriser, and should train finance staff to recognise BEC warning signs."),
                ("6. Recovery expectations",
                 "Recovery of funds is not guaranteed. The likelihood of recovery is highest when the "
                 "fraud is reported within 24 hours of the transfer, before the funds are moved out of "
                 "the beneficiary account."),
            ],
        ],
    },
    "corporate-internet-banking-security-policy.pdf": {
        "title": "Corporate Internet Banking Security Standard",
        "meta": "Document ID: AB-IT-STD-012 | Version 2.0 | Owner: Information Security Office",
        "pages": [
            [
                ("1. Scope",
                 "This standard applies to the AB BizConnect corporate internet banking platform and "
                 "to all corporate customer users of the platform."),
                ("2. Authentication",
                 "Every login requires a user ID, a password and a one-time approval through the "
                 "AB SecureSign mobile token. Passwords must be at least 12 characters long and must "
                 "be changed every 180 days. The last 5 passwords cannot be reused."),
                ("3. Transaction signing",
                 "Every payment above RM 10,000 must be signed with AB SecureSign by an authoriser. "
                 "The signing screen shows the beneficiary name, account number and amount so that "
                 "the authoriser can confirm the details before approving."),
            ],
            [
                ("4. Cooling-off period for new beneficiaries",
                 "When a new beneficiary is added, payments above RM 50,000 to that beneficiary are "
                 "held for a cooling-off period of 12 hours. The company administrators receive an "
                 "email and push notification when a new beneficiary is added."),
                ("5. Monitoring and logging",
                 "All user logins, failed logins, beneficiary changes and limit changes are logged. "
                 "Logs are retained for at least 2 years and are reviewed by the Information Security "
                 "Office for unusual patterns."),
                ("6. Reporting a security incident",
                 "Customers who suspect that their credentials have been compromised must call the "
                 "24-hour corporate fraud hotline immediately. The hotline can suspend the affected "
                 "user ID while the incident is investigated."),
            ],
        ],
    },
}


def build(filename: str, spec: dict) -> Path:
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_title(spec["title"])
    pdf.set_author("BankAssist AI synthetic data generator")
    pdf.set_creation_date(__import__("datetime").datetime(2026, 1, 1))  # deterministic
    for page_no, sections in enumerate(spec["pages"], start=1):
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 15)
        pdf.multi_cell(0, 8, spec["title"] + ("" if page_no == 1 else " (continued)"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "I", 8)
        pdf.multi_cell(0, 5, BANNER, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(0, 6, spec["meta"], new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
        for heading, body in sections:
            pdf.set_font("Helvetica", "B", 11)
            pdf.multi_cell(0, 7, heading, new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 10)
            pdf.multi_cell(0, 5.5, body, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
    out = OUT_DIR / filename
    pdf.output(str(out))
    return out


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, spec in DOCUMENTS.items():
        print("wrote", build(name, spec))
