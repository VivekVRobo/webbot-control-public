"""
Unit tests for CodeHealer sandbox validation
"""
from core.engine.code_healer import CodeHealer


def test_validate_and_execute_valid_python():
    healer = CodeHealer()
    code = """
def add(a, b): return a + b
print("RESULT:", add(10, 20))
"""
    ok, out, err = healer.validate_and_execute(code, language="python")
    assert ok is True
    assert "RESULT: 30" in out
    assert err == ""


def test_validate_and_execute_syntax_error():
    healer = CodeHealer()
    code = "def broken(;: print('syntax error')"
    ok, _out, err = healer.validate_and_execute(code, language="python")
    assert ok is False
    assert "SyntaxError" in err


def test_validate_and_execute_runtime_exception():
    healer = CodeHealer()
    code = """
x = 10 / 0
"""
    ok, _out, err = healer.validate_and_execute(code, language="python")
    assert ok is False
    assert "ZeroDivisionError" in err
