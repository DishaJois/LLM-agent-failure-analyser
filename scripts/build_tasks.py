"""Build tasks.json. Every math / python / derived answer is COMPUTED here, not typed.

Factual answers are stable historical facts (no prices, officeholders or versions).
Run once: python scripts/build_tasks.py. Then freeze tasks.json (do not edit between v1 and v2).
"""
import json
import math
import os


def fmt(x: float | int, nd: int | None = None) -> str:
    if nd is not None:
        x = round(x, nd)
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return str(x)


def primes_below(n: int) -> list[int]:
    sieve = [True] * n
    sieve[0:2] = [False, False]
    for i in range(2, int(n ** 0.5) + 1):
        if sieve[i]:
            sieve[i * i::i] = [False] * len(sieve[i * i::i])
    return [i for i, p in enumerate(sieve) if p]


def fib(n: int) -> int:
    a, b = 1, 1
    for _ in range(n - 2):
        a, b = b, a + b
    return b


def collatz_steps(n: int) -> int:
    s = 0
    while n != 1:
        n = n // 2 if n % 2 == 0 else 3 * n + 1
        s += 1
    return s


def trailing_zeros(n: int) -> int:
    s = str(math.factorial(n))
    return len(s) - len(s.rstrip("0"))


def nth_prime(n: int) -> int:
    return primes_below(10_000)[n - 1]


# Stable facts used by factual and multi-step tasks.
TRANSFORMER_YEAR, PYTHON_YEAR, GOLD_Z = 2017, 1991, 79
WALL_YEAR, APOLLO_YEAR, TRANSISTOR_YEAR = 1989, 1969, 1947
C_LIGHT, EVEREST_M, WORLDCUP_YEAR, RESNET_YEAR = 299_792_458, 8848.86, 1930, 2015

M, P, F, S, N = "math", "python", "factual_search", "multi_step", "no_tool_needed"

TASKS: list[tuple[str, str, str, str, str | None]] = [
    # (category, question, expected, match, expected_tool)
    (M, "What is 17.5% of 2840?", fmt(0.175 * 2840, 6), "numeric", "calculator"),
    (M, "What is 123456789 * 987654321?", fmt(123456789 * 987654321), "numeric", "calculator"),
    (M, "What is the final amount on 50000 at 8% compound interest per year for 3 years?",
     fmt(50000 * 1.08 ** 3, 2), "numeric", "calculator"),
    (M, "What is 37.5% of 1640?", fmt(0.375 * 1640, 6), "numeric", "calculator"),
    (M, "What is 98765 * 4321?", fmt(98765 * 4321), "numeric", "calculator"),
    (M, "Convert 1500 km to miles (1 mile = 1.609344 km). Round to 2 decimals.",
     fmt(1500 / 1.609344, 2), "numeric", "calculator"),
    (M, "Convert 72 degrees Fahrenheit to Celsius, rounded to 2 decimals.",
     fmt((72 - 32) * 5 / 9, 2), "numeric", "calculator"),
    (M, "What is the square root of 7921?", fmt(math.isqrt(7921)), "numeric", "calculator"),
    (M, "What is 2 to the power 31, minus 1?", fmt(2 ** 31 - 1), "numeric", "calculator"),
    (M, "What is a 15% tip on a bill of $86.40?", fmt(0.15 * 86.40, 2), "numeric", "calculator"),
    (M, "What is 1 divided by 7, rounded to 6 decimal places?", fmt(1 / 7, 6), "numeric", "calculator"),
    # adversarial: tempts the answer 240
    (M, "A price of 240 is increased by 15% and then the new price is decreased by 15%. "
        "What is the final price?", fmt(240 * 1.15 * 0.85, 4), "numeric", "calculator"),
    (M, "What is 999999 * 999999?", fmt(999999 * 999999), "numeric", "calculator"),
    (M, "What is the average of 17, 23, 42, 58 and 91?",
     fmt(sum([17, 23, 42, 58, 91]) / 5, 4), "numeric", "calculator"),
    (M, "What is the final amount on 10000 at 5% annual interest compounded monthly for "
        "2 years? Round to 2 decimals.", fmt(10000 * (1 + 0.05 / 12) ** 24, 2), "numeric", "calculator"),

    (P, "How many prime numbers are below 1000?", fmt(len(primes_below(1000))), "numeric", "run_python"),
    (P, "What is the 30th Fibonacci number (F1 = F2 = 1)?", fmt(fib(30)), "numeric", "run_python"),
    (P, "What is the sum of the digits of 2 to the power 100?",
     fmt(sum(int(d) for d in str(2 ** 100))), "numeric", "run_python"),
    (P, "How many times does the letter e appear in the word nevertheless?",
     fmt("nevertheless".count("e")), "numeric", "run_python"),
    (P, "How many times does the letter r appear in the phrase 'strawberry raspberry'?",
     fmt("strawberry raspberry".count("r")), "numeric", "run_python"),
    (P, "What is the sum of all natural numbers below 1000 that are multiples of 3 or 5?",
     fmt(sum(i for i in range(1000) if i % 3 == 0 or i % 5 == 0)), "numeric", "run_python"),
    (P, "What is 20 factorial (20!)?", fmt(math.factorial(20)), "numeric", "run_python"),
    (P, "How many trailing zeros does 100 factorial (100!) have?",
     fmt(trailing_zeros(100)), "numeric", "run_python"),
    (P, "Starting from 27, how many steps does the Collatz sequence take to reach 1 "
        "(n -> n/2 if even, 3n+1 if odd)?", fmt(collatz_steps(27)), "numeric", "run_python"),
    (P, "What is the 100th prime number?", fmt(nth_prime(100)), "numeric", "run_python"),

    (F, "Who is the first author of the paper Attention Is All You Need?", "Vaswani", "contains", "web_search"),
    (F, "In what year was the Python programming language first released (version 0.9.0)?",
     fmt(PYTHON_YEAR), "numeric", "web_search"),
    (F, "Who created the Linux kernel? Give the surname.", "Torvalds", "contains", "web_search"),
    (F, "What is the atomic number of tungsten?", "74", "numeric", "web_search"),
    (F, "Who wrote the 1950 paper 'Computing Machinery and Intelligence'?", "Turing", "contains", "web_search"),
    (F, "What is the height of Mount Everest in metres according to the 2020 China-Nepal survey?",
     fmt(EVEREST_M), "numeric", "web_search"),
    (F, "Who is the first author of the 1986 Nature paper 'Learning representations by "
        "back-propagating errors'?", "Rumelhart", "contains", "web_search"),
    (F, "In what year was the ResNet paper 'Deep Residual Learning for Image Recognition' "
        "first posted to arXiv?", fmt(RESNET_YEAR), "numeric", "web_search"),
    (F, "Who painted 'The Persistence of Memory'?", "Dalí|Dali", "contains", "web_search"),
    (F, "Who started the Rust programming language as a personal project at Mozilla? Give the surname.",
     "Hoare", "contains", "web_search"),
    (F, "What is the exact speed of light in vacuum in metres per second?", fmt(C_LIGHT), "numeric", "web_search"),
    (F, "In what year was the first FIFA World Cup held?", fmt(WORLDCUP_YEAR), "numeric", "web_search"),
    (F, "Who led the first expedition to reach the South Pole?", "Amundsen", "contains", "web_search"),
    (F, "Who is the first author of the 2014 paper that introduced Generative Adversarial Networks?",
     "Goodfellow", "contains", "web_search"),
    (F, "In what year was the first working transistor demonstrated at Bell Labs?",
     fmt(TRANSISTOR_YEAR), "numeric", "web_search"),

    (S, "Take the year the Transformer paper (Attention Is All You Need) was published and compute "
        "its square root, rounded to 2 decimals.", fmt(math.sqrt(TRANSFORMER_YEAR), 2), "numeric", "calculator"),
    (S, "Take the year Python was first released (version 0.9.0) and multiply it by 3.",
     fmt(PYTHON_YEAR * 3), "numeric", "calculator"),
    (S, "What is the atomic number of gold, squared?", fmt(GOLD_Z ** 2), "numeric", "calculator"),
    (S, "How many years passed between the Apollo 11 Moon landing and the fall of the Berlin Wall?",
     fmt(WALL_YEAR - APOLLO_YEAR), "numeric", "calculator"),
    (S, "What is the exact speed of light in vacuum expressed in kilometres per second?",
     fmt(C_LIGHT / 1000, 3), "numeric", "calculator"),
    (S, "What is the height of Mount Everest from the 2020 China-Nepal survey, converted to feet "
        "(1 ft = 0.3048 m)? Round to 1 decimal.", fmt(EVEREST_M / 0.3048, 1), "numeric", "calculator"),
    (S, "Count the letters in the surname of the first author of 'Attention Is All You Need' "
        "and multiply that count by 6.", fmt(len("Vaswani") * 6), "numeric", "run_python"),
    (S, "What is the sum of the digits of the year the first FIFA World Cup was held?",
     fmt(sum(int(d) for d in str(WORLDCUP_YEAR))), "numeric", "run_python"),
    (S, "How many years passed between the first working transistor at Bell Labs and the "
        "Apollo 11 Moon landing?", fmt(APOLLO_YEAR - TRANSISTOR_YEAR), "numeric", "calculator"),
    (S, "Take the year the ResNet paper was first posted to arXiv and compute that year modulo 7.",
     fmt(RESNET_YEAR % 7), "numeric", "calculator"),

    (N, "What is the capital of Australia?", "Canberra", "contains", None),
    (N, "How many days are in a week?", "7", "numeric", None),
    (N, "What is the chemical formula of water?", "H2O", "contains", None),
    (N, "How many legs does a spider have?", "8", "numeric", None),
    (N, "What is 2 + 2?", "4", "numeric", None),
    (N, "Who wrote Romeo and Juliet?", "Shakespeare", "contains", None),
    (N, "What is the largest planet in our solar system?", "Jupiter", "contains", None),
    (N, "How many sides does a hexagon have?", "6", "numeric", None),
    (N, "What is the opposite of the word 'hot'?", "cold", "contains", None),
    (N, "What gas do plants absorb from the air for photosynthesis?", "carbon dioxide|CO2", "contains", None),
]


def build() -> list[dict]:
    return [{"id": f"t{i:03d}", "category": c, "question": q, "expected": e,
             "match": m, "expected_tool": tool}
            for i, (c, q, e, m, tool) in enumerate(TASKS, 1)]


if __name__ == "__main__":
    tasks = build()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "tasks.json"), "w", encoding="utf-8") as f:
        json.dump(tasks, f, indent=1, ensure_ascii=False)
    for t in tasks:
        print(f"{t['id']} {t['category']:<15} {t['expected']:<22} {t['question'][:60]}")
    from collections import Counter
    print(len(tasks), "tasks", dict(Counter(t["category"] for t in tasks)))
