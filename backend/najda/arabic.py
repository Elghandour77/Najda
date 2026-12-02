"""Tiny Arabic wording helpers (Egyptian dialect)."""


def count_cars(n: int) -> str:
    if n == 1:
        return "عربية واحدة"
    if n == 2:
        return "عربيتين"
    if 3 <= n <= 10:
        return f"{n} عربيات"
    return f"{n} عربية"
