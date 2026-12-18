"""Amounts in words for printed vouchers and invoices (US dollars)."""
from decimal import ROUND_HALF_UP, Decimal

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen").split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
SCALES = ((10**9, "billion"), (10**6, "million"), (1000, "thousand"))


def _under_1000(n):
    out = []
    if n >= 100:
        out.append(ONES[n // 100] + " hundred")
        n %= 100
    if n >= 20:
        out.append(TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else ""))
    elif n or not out:
        out.append(ONES[n])
    return " ".join(out)


def int_words(n):
    if n < 1000:
        return _under_1000(n)
    parts = []
    for size, name in SCALES:
        if n >= size:
            parts.append(int_words(n // size) + " " + name)
            n %= size
    if n:
        parts.append(_under_1000(n))
    return " ".join(parts)


def amount_in_words(amount):
    """1250.5 -> 'One thousand two hundred fifty US dollars and 50 cents'."""
    a = Decimal(amount or 0).quantize(Decimal("0.01"), ROUND_HALF_UP)
    neg = a < 0
    a = abs(a)
    dollars, cents = int(a), int((a - int(a)) * 100)
    s = int_words(dollars) + (" US dollar" if dollars == 1 else " US dollars")
    if cents:
        s += f" and {cents} cent" + ("" if cents == 1 else "s")
    s = s[0].upper() + s[1:]
    return ("Minus " + s[0].lower() + s[1:]) if neg else s
