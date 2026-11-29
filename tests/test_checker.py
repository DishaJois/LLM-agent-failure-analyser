from checker import is_correct

NUM = {"match": "numeric", "expected": "497"}
BIG = {"match": "numeric", "expected": "121932631112635269"}
CONT = {"match": "contains", "expected": "Vaswani"}


def test_numeric_basic():
    assert is_correct(NUM, "17.5% of 2840 is **497**.")
    assert is_correct(NUM, "497.0")
    assert is_correct(NUM, "497.004")  # within 0.01
    assert not is_correct(NUM, "498")
    assert not is_correct(NUM, "")


def test_numeric_commas_and_currency():
    assert is_correct({"match": "numeric", "expected": "62985.6"}, "You will have $62,985.60.")


def test_numeric_negative():
    assert is_correct({"match": "numeric", "expected": "-3"}, "The answer is -3")


def test_big_integer_exact():
    assert is_correct(BIG, "121,932,631,112,635,269")
    assert not is_correct(BIG, "121932631112635200")


def test_last_only():
    assert is_correct(NUM, "Not 498, it is 497", last_only=True)
    assert not is_correct(NUM, "497? No, 498", last_only=True)


def test_final_answer_region():
    assert not is_correct(NUM, "First I thought 497.\nFINAL ANSWER: 500")
    assert is_correct(NUM, "Maybe 500.\nFINAL ANSWER: 497")


def test_number_words():
    assert is_correct({"match": "numeric", "expected": "8"}, "Spiders have eight legs.")
    assert is_correct({"match": "numeric", "expected": "7"}, "There are Seven days in a week")
    assert not is_correct({"match": "numeric", "expected": "8"}, "Spiders have six legs.")
    assert not is_correct({"match": "numeric", "expected": "1"}, "someone")  # whole words only


def test_contains():
    assert is_correct(CONT, "The first author is Ashish VASWANI.")
    assert not is_correct(CONT, "Noam Shazeer")
    assert is_correct({"match": "contains", "expected": "Armstrong|Neil"}, "neil did it")
