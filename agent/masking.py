"""Removes secrets and personal data. Everything the agent reads passes through here first."""
import re
from datetime import date, timedelta
from decimal import Decimal

SECRET_KEY = r"[\w.-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|credential)[\w.-]*"
PERSONAL_COLUMN = re.compile(
    r"(?:^|_)(?:(?:customer|client|first|last|middle|full|contact|recipient|person|user)_?name|e?mail|phone|mobile|"
    r"(?:street|home|postal|shipping|billing)_?address|address|ssn|aadhaar|pan|passport|dob|birth_?date|card_?number)(?:_|$)", re.I)
SECRET_COLUMN = re.compile(SECRET_KEY, re.I)

PATTERNS = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)),
    ("SECRET", re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*")),
    ("SECRET", re.compile(r"\b(?:sk|pk|rk)[-_][\w-]{16,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[\w-]{30,}|\bgh[pousr]_\w{30,}|\bgithub_pat_\w{30,}|\bxox[abprs]-[\w-]{10,}|\bya29\.[\w-]{20,}")),
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("PHONE", re.compile(r"(?<![\w.:-])\+\d{1,3}[ -]?\(?\d{2,5}\)?(?:[ -]?\d{2,5}){1,4}(?![\w])")),
    ("PHONE", re.compile(r"(?<![\w.:+-])\(?\d{3}\)?[ -]\d{3}-\d{4}(?![\w-])")),
]
URL_CREDENTIALS = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s:/@]*:)([^\s@/]+)(@)", re.I)
BEARER = re.compile(r"(\b(?:bearer|basic)\s+)([\w.~+/=-]{12,})", re.I)
ASSIGNMENT = re.compile(rf"(?P<k>\b{SECRET_KEY}[\"']?\s*(?::|=>|=)\s*)(?P<v>\"[^\"\n]*\"|'[^'\n]*'|[^\s,;}}\]]+)", re.I)
SQL_PASSWORD = re.compile(r"(\bpassword\s+)('[^']*')", re.I)
CARD = re.compile(r"(?<![\w.+-])\d(?:[ -]?\d){12,18}(?![\w-])")
CODE_VALUE = re.compile(r"^(?:None|null|true|false|\$\{?[A-Z_]+\}?|os\.|self\.|config\b|<|\d+$)", re.I)


def _luhn(text):
    digits = [int(c) for c in text if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    return sum(d if i % 2 == 0 else sum(divmod(d * 2, 10)) for i, d in enumerate(reversed(digits))) % 10 == 0


class Masker:
    """Gives the same value the same label within one incident, so patterns stay visible."""

    def __init__(self):
        self.seen = {}
        self.counts = {}

    def label(self, kind, value):
        key = (kind, value)
        if key not in self.seen:
            self.counts[kind] = self.counts.get(kind, 0) + 1
            self.seen[key] = f"[{kind}_{self.counts[kind]}]"
        return self.seen[key]

    def text(self, value):
        value = str(value)
        value = PATTERNS[0][1].sub(lambda m: self.label("PRIVATE_KEY", m[0]), value)
        value = URL_CREDENTIALS.sub(lambda m: m[1] + self.label("SECRET", m[2]) + m[3], value)
        value = BEARER.sub(lambda m: m[1] + self.label("SECRET", m[2]), value)
        value = SQL_PASSWORD.sub(lambda m: m[1] + self.label("SECRET", m[2]), value)
        value = ASSIGNMENT.sub(self._assignment, value)
        value = CARD.sub(lambda m: self.label("CARD", m[0]) if _luhn(m[0]) else m[0], value)
        for kind, pattern in PATTERNS[1:]:
            value = pattern.sub(lambda m, k=kind: self.label(k, m[0]), value)
        return value

    def _assignment(self, m):
        raw = m["v"].strip("\"'")
        if not raw or raw.startswith("[") or CODE_VALUE.match(raw):
            return m[0]
        return m["k"] + self.label("SECRET", raw)

    def cell(self, column, value):
        """Masks one table value, using the column name as an extra hint."""
        if isinstance(value, str) and value:
            if PERSONAL_COLUMN.search(column):
                return self.label("PERSONAL", value)
            if SECRET_COLUMN.fullmatch(column):
                return self.label("SECRET", value)
        return self.data(value)

    @staticmethod
    def mentions_personal(query):
        """True if the SQL touches a personal column or turns whole rows into text."""
        bare = re.sub(r"'(?:[^']|'')*'", "''", query)
        return any(PERSONAL_COLUMN.search(w) for w in re.findall(r"\w+", bare)) or bool(
            re.search(r"\b(?:row_to_json|to_jsonb?|jsonb?_agg|jsonb?_build_\w+|xmlforest|query_to_xml|table_to_xml|hstore|array_agg|string_agg|concat(?:_ws)?|format)\b|::\s*(?:text|varchar|jsonb?)", bare, re.I)
            and re.search(r"\bfrom\b", bare, re.I) and re.search(r"customer|client|user|person|contact|recipient|patient|employee", bare, re.I))

    def result(self, columns, rows, query=""):
        """Mask a query result. columns: (shown name, real column name or None if computed)."""
        guard = self.mentions_personal(query)
        out = []
        for row in rows:
            cells = []
            for (name, real), value in zip(columns, row):
                if value is None or isinstance(value, bool):
                    cells.append(value)
                elif real and PERSONAL_COLUMN.search(real):  # the true origin, whatever the alias says
                    cells.append(self.label("PERSONAL", str(value)))
                elif not real and guard and not isinstance(value, (int, float, Decimal, date, timedelta)):
                    cells.append(self.label("PERSONAL", str(value)))
                else:
                    cells.append(self.cell(name, value))
            out.append(cells)
        return out

    def data(self, value):
        if isinstance(value, dict):
            return {k: self.cell(str(k), v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.data(v) for v in value]
        return self.text(value) if isinstance(value, str) else value
