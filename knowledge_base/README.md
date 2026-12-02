# Synthetic knowledge base

All documents in `source/` were written for this project. They describe **Anggerik Bank**, a
fictional institution, and every document carries a "FICTIONAL DOCUMENT" banner.

| File | Type | Content |
|---|---|---|
| corporate-account-opening-guideline.md | Guideline | Entity types, mandatory documents, beneficial ownership, onboarding risk rating, turnaround times |
| fraud-escalation-procedure.md | SOP | Severity levels S1–S4, escalation path, fund recall, tipping-off, case closure |
| customer-verification-guideline.md | Guideline | Call-back verification, verification questions, maker-checker, red flags |
| payment-operations-procedure.md | SOP | Channels and cut-off times, limits, bulk files, returns, investigations |
| trade-finance-faq.md | Product FAQ | Letters of credit, bank guarantees, import financing |
| cash-management-faq.md | Product FAQ | Corporate internet banking roles, lockout, tokens, statements |
| aml-cft-general-principles.md | Educational summary | General, publicly known AML/CFT concepts (CDD, EDD, PEP, STR, tipping-off) |
| business-email-compromise-advisory.pdf | Advisory (PDF, 2 pages) | BEC scenarios, warning signs, staff actions, customer advice |
| corporate-internet-banking-security-policy.pdf | Standard (PDF, 2 pages) | Authentication, transaction signing, new-beneficiary cooling-off, logging |

## Assumptions

* Amounts are in Malaysian Ringgit (RM). Thresholds, time limits, form numbers and product terms
  are **invented** for the demo and are not the rules of any real bank or payment system.
* Names of public payment rails (DuitNow, IBG, RENTAS) and public bodies (SSM, Bank Negara
  Malaysia) are used only as context; cut-off times attributed to them are fictional.
* The AML/CFT summary paraphrases general concepts and is not regulatory text.
* No real customer data, account numbers, internal procedures or fraud-detection rules are used.

## Reproducibility

The PDFs are generated from text in `scripts/generate_pdfs.py`:

```bash
python scripts/generate_pdfs.py
```

Documents are validated at ingestion: supported type, non-empty, UTF-8 text, extractable PDF text
layer, and unique SHA-256 hash.
