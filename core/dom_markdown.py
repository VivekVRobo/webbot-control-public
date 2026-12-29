"""
Unified DOM-to-Markdown Extractor
Safely extracts markdown-formatted text and code blocks from live browser DOMs
across ChatGPT, Claude, Gemini, DeepSeek, and other AI chat interfaces.
Uses an off-screen clone so live React/Angular/Vue components are NEVER mutated.
"""
from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("core.dom_markdown")

DOM_TO_MARKDOWN_JS = r"""
el => {
    try {
        // Clone off-screen so the live application DOM is never mutated
        const clone = el.cloneNode(true);
        clone.style.position = 'fixed';
        clone.style.left = '-99999px';
        clone.style.top = '0';
        clone.style.opacity = '0';
        clone.style.pointerEvents = 'none';
        document.body.appendChild(clone);

        try {
            const codeBlocks = clone.querySelectorAll('code-block, pre');
            codeBlocks.forEach(block => {
                const codeEl = block.querySelector('code') || block.querySelector('.code-container') || block;
                let lang = block.getAttribute('language') || '';
                if (!lang && codeEl && codeEl.className) {
                    const m = codeEl.className.match(/(?:language-|lang-)(\w+)/);
                    if (m) lang = m[1];
                }
                if (!lang) {
                    const headerLang = block.querySelector('.code-header, [class*="language"], [class*="header"]');
                    if (headerLang && headerLang.innerText) {
                        const t = headerLang.innerText.trim().toLowerCase();
                        if (/^[a-z0-9+#]+$/.test(t)) lang = t;
                    }
                }
                let codeText = (codeEl ? codeEl.innerText : block.innerText);
                codeText = codeText
                    .replace(/^\s*(Copy code|Copy|Use code with caution\.|Python|Bash|JavaScript|TypeScript)\s*\n/i, '')
                    .replace(/\s*(Copy code|Copy)\s*$/i, '')
                    .trim();

                block.innerText = `\n\n\`\`\`${lang || 'python'}\n${codeText}\n\`\`\`\n\n`;
            });

            // Strip suggestion chips / follow-up prompts / action bars
            const ignored = clone.querySelectorAll('div.suggestion-chips, div[class*="suggestion"], div.fact-check-container, div.response-actions, div[class*="actions-container"], mat-chip-set');
            ignored.forEach(ig => ig.remove());

            const text = clone.innerText ? clone.innerText.trim() : '';
            return text;
        } finally {
            document.body.removeChild(clone);
        }
    } catch (e) {
        return el.innerText ? el.innerText.trim() : '';
    }
}
"""

def extract_dom_markdown(element: Any) -> str:
    """Extracts markdown text from a Playwright element handle or locator."""
    if element is None:
        return ""
    try:
        res = element.evaluate(DOM_TO_MARKDOWN_JS)
        if isinstance(res, str) and res.strip():
            return res.strip()
    except Exception as exc:  # noqa: BLE001
        log.debug("DOM_MARKDOWN_EVAL_ERROR error=%r", exc)
    try:
        return element.inner_text().strip()
    except Exception:  # noqa: BLE001
        return ""


class DomMarkdownParser:
    """Wrapper class providing static access to DOM-to-Markdown extraction."""
    extract = staticmethod(extract_dom_markdown)
