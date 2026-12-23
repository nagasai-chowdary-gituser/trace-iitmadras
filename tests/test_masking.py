import pytest

from agent.masking import Masker

SECRETS = ["hunter2-secret", "sk-proj-abcdefghijklmnop1234", "p4ssw0rd!", "AKIAABCDEFGHIJKLMNOP", "asha@example.com",
           "+91-9812345678", "+91 98123 45678", "4111 1111 1111 1111", "eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.abc"]


def test_secrets_and_personal_data_are_removed():
    text = (f"password={SECRETS[0]} key {SECRETS[1]} postgres://u:{SECRETS[2]}@db/x aws {SECRETS[3]} mail {SECRETS[4]} "
            f"tel {SECRETS[5]} {SECRETS[7]} or {SECRETS[6]} jwt {SECRETS[8]}")
    masked = Masker().text(text)
    assert not [s for s in SECRETS if s in masked]


def test_useful_text_survives():
    text = "2030-01-01T10:00:00Z ERROR run=491 batch_size: 60 status 429 order 20260101 commit 6f93e02 total_tokens: 4000"
    assert Masker().text(text) == text


def test_same_value_gets_the_same_label():
    m = Masker()
    assert m.text("a@b.com") == m.text("a@b.com") != m.text("c@d.com")


@pytest.mark.parametrize("columns, query", [
    ([("x", "customer_name")], "select customer_name as x from t"),
    ([("x", None)], "select customer_name || '' as x from t"),
    ([("x", None)], "select string_agg(customer_name, ',') as x from t"),
    ([("x", None)], "with a as (select upper(phone) p from t) select p as x from a"),
    ([("x", None)], "select row_to_json(c) as x from customers c"),
    ([("x", None)], "select c::text as x from customers c"),
])
def test_aliases_and_computed_sql_are_masked(columns, query):
    assert Masker().result(columns, [["Asha Rao"]], query)[0][0].startswith("[PERSONAL")


def test_lists_and_whole_rows_are_masked():
    rows = Masker().result([("x", None)], [[["Asha Rao", "Ravi"]]], "select array_agg(full_name) x from t")
    assert "Asha" not in str(rows)


def test_counts_stay_readable():
    assert Masker().result([("n", None), ("region", "region")], [[42, "north"]], "select count(email) n, region from t group by 2") == [[42, "north"]]
