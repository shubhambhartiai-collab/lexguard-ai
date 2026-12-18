import re
from typing import Dict, Tuple

def sanitize_contract_text(raw_text: str) -> Tuple[str, Dict[str, int]]:
    sanitized = raw_text
    summary = {
        "Emails": 0,
        "Phone Numbers": 0,
        "US SSN / UK NI IDs": 0,
        "Bank / IBAN / Routing Accounts": 0,
        "Sensitive Bank Balances": 0,
    }
    sanitized, summary["Emails"] = re.subn(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "[REDACTED_EMAIL]", sanitized)
    sanitized, c_ssn = re.subn(r"\b\d{3}-\d{2}-\d{4}\b", "[REDACTED_ID]", sanitized)
    sanitized, c_ni = re.subn(r"\b[A-CEGHJ-PR-TW-Z]{2}\s?\d{2}\s?\d{2}\s?\d{2}\s?[A-D]\b", "[REDACTED_ID]", sanitized, flags=re.I)
    summary["US SSN / UK NI IDs"] = c_ssn + c_ni
    sanitized, c_iban = re.subn(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", "[REDACTED_ACCOUNT]", sanitized)
    sanitized, c_acct = re.subn(r"\b(?:sort\s*code|routing(?:\s*number)?|account(?:\s*number|\s*no\.?)?|acct(?:\s*no\.?)?)[:#\s-]*[A-Z0-9-]{6,18}\b", "[REDACTED_ACCOUNT]", sanitized, flags=re.I)
    summary["Bank / IBAN / Routing Accounts"] = c_iban + c_acct
    sanitized, summary["Phone Numbers"] = re.subn(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{2,4})[\s.-]\d{3,4}[\s.-]\d{4}(?!\w)", "[REDACTED_PHONE]", sanitized)
    sanitized, summary["Sensitive Bank Balances"] = re.subn(r"((?:bank|account|closing|available|current)\s+balance(?:\s+of|\s*:)?\s*)([\$£€]\s?\d{1,3}(?:,\d{3})*(?:\.\d{2})?)", r"\1[REDACTED_BALANCE]", sanitized, flags=re.I)
    return sanitized, summary

def format_redaction_summary(summary: Dict[str, int]) -> str:
    parts = [f"{count} {label}" for label, count in summary.items() if count > 0]
    return ", ".join(parts) + " masked locally." if parts else "0 sensitive PII items detected."
