"""
Unit tests for Chain-of-Thought Reasoning Extractor
"""
from core.reasoning_extractor import extract_reasoning


def test_extract_closed_think_tags():
    raw = """<think>
1. The user wants a thread-safe token bucket.
2. I need to use asyncio.Lock and monotonic time.
</think>

Here is the production-ready solution:
```python
import asyncio
```
"""
    res = extract_reasoning(raw)
    assert res.has_thinking is True
    assert "1. The user wants a thread-safe token bucket." in res.thought
    assert "<think>" not in res.answer
    assert "Here is the production-ready solution:" in res.answer


def test_extract_unclosed_streaming_think():
    raw = """<think>
I am analyzing the race condition in the snippet...
"""
    res = extract_reasoning(raw)
    assert res.has_thinking is True
    assert "I am analyzing the race condition" in res.thought


def test_no_thinking_returns_clean():
    raw = "Direct response without any thinking block."
    res = extract_reasoning(raw)
    assert res.has_thinking is False
    assert res.thought == ""
    assert res.answer == raw
