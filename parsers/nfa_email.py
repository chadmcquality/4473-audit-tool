"""Local copy-to-clipboard helpers for NFA / Form 4 missing emails.

Exact NFA verbiage is owner-supplied later — placeholder text is clearly marked.
"""

from __future__ import annotations


PLACEHOLDER_NOTICE = (
    "[PLACEHOLDER — paste final NFA email wording from ownership when ready]"
)


def missing_form4_email_text(
    *,
    serial: str,
    make: str = "",
    model: str = "",
    ffl_number: str = "",
    ein_number: str = "",
    store_name: str = "",
    txn: str = "",
) -> str:
    gun = " ".join(x for x in (make, model) if x).strip() or "(make/model on 4473)"
    return (
        f"{PLACEHOLDER_NOTICE}\n\n"
        f"Subject: NFA item removal request — Serial {serial or '(unknown)'}\n\n"
        f"To whom it may concern,\n\n"
        f"Please remove the following NFA item from our books / correct the pending "
        f"transfer record. A Form 4 was not available for this disposition as required "
        f"by our current store policy.\n\n"
        f"Store: {store_name or '(store)'}\n"
        f"FFL: {ffl_number or '(FFL in Settings)'}\n"
        f"EIN: {ein_number or '(EIN in Settings)'}\n"
        f"4473 transaction #: {txn or '(txn)'}\n"
        f"Serial number: {serial or '(serial)'}\n"
        f"Firearm: {gun}\n\n"
        f"Thank you,\n"
        f"{store_name or 'FFL'}\n"
    )


def normalize_ffl(value: str) -> str:
    return "".join(ch for ch in (value or "").upper() if ch.isalnum())


def ffl_matches(configured: str, on_form: str) -> bool:
    a, b = normalize_ffl(configured), normalize_ffl(on_form)
    if not a or not b:
        return True  # nothing to compare yet
    return a == b or a in b or b in a
