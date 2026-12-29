"""
Unit tests for Universal Polyglot Code Cleaner
"""
from core.code_cleaner import clean_bash, clean_javascript, clean_json, clean_python, clean_sql


def test_clean_python_removes_trailing_explanation():
    dirty = """import math

def calculate_hypotenuse(a: float, b: float) -> float:
    return math.sqrt(a**2 + b**2)

Why this works:
The Pythagorean theorem states that a^2 + b^2 = c^2.
"""
    cleaned = clean_python(dirty)
    assert "Why this works:" not in cleaned
    assert "return math.sqrt(a**2 + b**2)" in cleaned
    # Ensure it compiles cleanly
    import ast
    ast.parse(cleaned)


def test_clean_json_removes_conversational_text():
    dirty = """Here is your JSON configuration:
{
  "name": "web-bot",
  "version": "2.0.0",
  "enabled": true
}
Note: make sure to keep enabled set to true.
"""
    cleaned = clean_json(dirty)
    assert cleaned.startswith("{")
    assert cleaned.endswith("}")
    import json
    data = json.loads(cleaned)
    assert data["name"] == "web-bot"
    assert data["enabled"] is True


def test_clean_javascript_removes_markdown_headers():
    dirty = """function debounce(fn, delayMs) {
  let timer = null;
  return function(...args) {
    clearTimeout(timer);
    timer = setTimeout(() => fn.apply(this, args), delayMs);
  };
}

### How to use
Call debounce with your event listener callback.
"""
    cleaned = clean_javascript(dirty)
    assert "### How to use" not in cleaned
    assert "clearTimeout(timer);" in cleaned


def test_clean_sql_removes_postamble():
    dirty = """SELECT u.id, u.username, COUNT(o.id) AS total_orders
FROM users u
LEFT JOIN orders o ON u.id = o.user_id
WHERE u.active = 1
GROUP BY u.id, u.username
ORDER BY total_orders DESC;

Explanation:
This query uses a LEFT JOIN to include users even if they have 0 orders.
"""
    cleaned = clean_sql(dirty)
    assert "Explanation:" not in cleaned
    assert "LEFT JOIN orders o" in cleaned
    assert cleaned.endswith(";")


def test_clean_bash_strips_prompts():
    dirty = """$ git checkout -b feature/robust-bots
$ git add .
$ git commit -m "Add self-healing capabilities"

Hope this helps! Let me know if you run into merge conflicts.
"""
    cleaned = clean_bash(dirty)
    assert "Hope this helps!" not in cleaned
    assert "$ " not in cleaned
    assert "git checkout -b feature/robust-bots" in cleaned
