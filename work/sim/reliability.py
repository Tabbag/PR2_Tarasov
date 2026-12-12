import random


def simulate(scheme, p, n, trials):
    success = 0

    for _ in range(trials):
        working = sum(random.random() < p for _ in range(n))

        if scheme == "series":
            success += working == n
        elif scheme == "parallel":
            success += working >= 1
        elif scheme == "2of3":
            success += working >= 2

    return success / trials


if __name__ == "__main__":
    random.seed(16747640)

    p = 0.88
    n = 3
    trials = 100000

    formulas = {
        "series": p ** n,
        "parallel": 1 - (1 - p) ** n,
        "2of3": 3 * p ** 2 * (1 - p) + p ** 3
    }

    print(f"p = {p}, n = {n}, trials = {trials}")
    print()
    print("Схема       Формула    Моделирование   Расхождение")

    for scheme, formula in formulas.items():
        result = simulate(scheme, p, n, trials)
        difference = abs(formula - result)

        print(
            f"{scheme:10}  {formula:.6f}   "
            f"{result:.6f}        {difference:.6f}"
        )