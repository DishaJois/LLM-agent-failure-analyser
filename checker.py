"""Answer checker: numeric match or case-insensitive contains match."""
import re
from decimal import Decimal, InvalidOperation
from typing import Any

NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")
FINAL_RE = re.compile(r"FINAL ANSWER:\s*(.+)", re.IGNORECASE | re.DOTALL)
NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
                "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
                "sixteen", "seventeen", "eighteen", "nineteen", "twenty"]
WORD_RE = re.compile(r"\b(" + "|".join(NUMBER_WORDS) + r")\b", re.IGNORECASE)


def words_to_digits(text: str) -> str:
    """'Spiders have eight legs' -> 'Spiders have 8 legs' (small numbers only)."""
    return WORD_RE.sub(lambda m: str(NUMBER_WORDS.index(m.group(1).lower())), text)


def answer_region(answer: str) -> str:
    """If the agent wrote 'FINAL ANSWER: ...', only check that part."""
    m = FINAL_RE.search(answer or "")
    return m.group(1) if m else (answer or "")


def numbers_in(text: str) -> list[Decimal]:
    out = []
    for n in NUM_RE.findall(words_to_digits(text).replace(",", "")):
        try:
            out.append(Decimal(n))
        except InvalidOperation:
            continue
    return out


def numeric_match(expected: str, text: str, last_only: bool = False) -> bool:
    exp = Decimal(expected)
    nums = numbers_in(text)
    if last_only:
        nums = nums[-1:]
    tol = max(Decimal("0.01"), Decimal("1e-9") * abs(exp))
    for n in nums:
        # Integer answers must match exactly: relative tolerance on an 18-digit
        # product would otherwise accept answers that are off by millions.
        if exp == exp.to_integral_value() and n == n.to_integral_value() and abs(exp) > 10**6:
            if n == exp:
                return True
        elif abs(n - exp) <= tol:
            return True
    return False


def contains_match(expected: str, text: str) -> bool:
    """expected may list alternatives separated by '|'."""
    low = text.lower()
    return any(alt.strip().lower() in low for alt in expected.split("|") if alt.strip())


def is_correct(task: dict[str, Any], answer: str, last_only: bool = False) -> bool:
    text = answer_region(answer)
    if task["match"] == "numeric":
        return numeric_match(str(task["expected"]), text, last_only)
    return contains_match(str(task["expected"]), text)
