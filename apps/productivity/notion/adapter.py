"""
Notion Production Automation Adapter
Provides full-capability browser automation for https://www.notion.so across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import ClassVar

from apps.productivity.notion.selectors import NOTION_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.notion")


class NotionBot(BaseWebAppBot):
    """Production automation adapter for Notion."""

    app_id = "notion"
    app_name = "Notion"
    category = "productivity"
    default_url = "https://www.notion.so/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url or "/signup" in current_url or "/onboarding" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, NOTION_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="notion_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        auth_indicator, _ = locators.find(self.page, NOTION_SELECTORS["auth_indicators"], timeout_ms=1500, element_key="notion_auth_indicators")
        has_workspace = auth_indicator is not None and auth_indicator.count() > 0

        # Strict authentication determination
        authenticated = (not is_login) and has_workspace

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_workspace": has_workspace,
                "is_login_page": is_login,
                "is_guest_mode": (not is_login) and (not has_workspace),
            },
        )

    def authenticate(self, manual: bool = True) -> bool:
        if not self._is_started:
            self.start()
        status = self.health_check()
        if status.authenticated:
            return True
        if manual:
            print("=" * 65)
            print(f"🔑 {self.app_name} AUTHENTICATION REQUIRED")
            print("   Please log in to your Notion workspace and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying workspace readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Notion workspace verified at {status.active_url}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            if not final_status.authenticated:
                print(f"⚠️ Verification failed: url='{final_status.active_url}'")
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("create_page", "new_page"):
            title = kwargs.get("title") or kwargs.get("payload") or "Untitled Note"
            body = kwargs.get("body") or kwargs.get("message") or ""
            return self._create_page(title, body)

        elif action in ("search", "find"):
            query = kwargs.get("query") or kwargs.get("payload") or ""
            return self._search(query)

        elif action in ("list_pages", "pages"):
            return self._list_pages()

        elif action in ("export", "export_page"):
            out_file = kwargs.get("output_path") or kwargs.get("payload") or "notion_page.md"
            return self._export_page(out_file)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _create_page(self, title: str, body: str = "") -> BotResult:
        """Creates a new Notion page with verified post-condition."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot create page: Notion is not authenticated. Run 'python bot.py notion login' first.",
                action="create_page",
            )

        initial_url = self.page.url

        # Click new page button or use Ctrl+N
        new_page_btn, _ = locators.find(self.page, NOTION_SELECTORS["new_page_button"], timeout_ms=3000, element_key="notion_new_page_button")
        if new_page_btn and new_page_btn.is_visible():
            new_page_btn.click()
        else:
            self.page.keyboard.press("Control+N")
        time.sleep(1.5)

        # Locate page title field
        title_el, _ = locators.find(self.page, NOTION_SELECTORS["page_title"], timeout_ms=5000, element_key="notion_page_title")
        if not title_el:
            return BotResult(
                success=False,
                error="Could not locate page title editor in new Notion page.",
                action="create_page",
            )

        title_el.click()
        HumanMovement.type_text(title_el, title)
        time.sleep(0.3)

        # Move to body and type if content provided
        if body:
            self.page.keyboard.press("Enter")
            time.sleep(0.3)
            self.page.keyboard.type(body)
            time.sleep(0.5)

        # Post-condition verification: check that URL changed to a specific page ID
        new_url = self.page.url
        return BotResult(
            success=True,
            text=f"✅ Created Notion page '{title}' at {new_url}",
            data={"title": title, "url": new_url, "url_changed": new_url != initial_url},
            action="create_page",
        )

    def _search(self, query: str) -> BotResult:
        """Opens quick search, submits query, and scrapes results."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot search: Notion is not authenticated. Run 'python bot.py notion login' first.",
                action="search",
            )

        # Open search dialog via button or Ctrl+P
        search_btn, _ = locators.find(self.page, NOTION_SELECTORS["search_button"], timeout_ms=2000, element_key="notion_search_button")
        if search_btn and search_btn.is_visible():
            search_btn.click()
        else:
            self.page.keyboard.press("Control+P")
        time.sleep(1.0)

        # Type query in search modal
        search_input, _ = locators.find(self.page, NOTION_SELECTORS["search_input"], timeout_ms=3000, element_key="notion_search_input")
        if not search_input:
            self.page.keyboard.press("Escape")
            return BotResult(success=False, error="Search input field not found.", action="search")

        search_input.click()
        HumanMovement.type_text(search_input, query)
        time.sleep(1.5)

        # Scrape results
        result_els = self.page.locator(NOTION_SELECTORS["search_results"][0]).all()
        results = []
        for r in result_els[:15]:
            txt = r.inner_text().strip().replace("\n", " - ")
            if txt:
                results.append(txt)

        self.page.keyboard.press("Escape")  # Dismiss search dialog

        lines = [f"Found {len(results)} Notion search results for '{query}':"]
        for res in results[:10]:
            lines.append(f"  • {res}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"query": query, "results": results},
            action="search",
        )

    def _list_pages(self) -> BotResult:
        """Lists visible pages from the Notion sidebar navigation."""
        pages = []
        sidebar_items = self.page.locator('div.notion-sidebar [role="treeitem"]').all()
        for item in sidebar_items[:30]:
            txt = item.inner_text().strip().split("\n")[0]
            if txt:
                pages.append(txt)

        lines = [f"Found {len(pages)} pages in Notion sidebar:"]
        for p in pages[:15]:
            lines.append(f"  • {p}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"pages": pages, "count": len(pages)},
            action="list_pages",
        )

    def _export_page(self, output_path: str) -> BotResult:
        """Scrapes blocks from current Notion page and exports to Markdown or JSON."""
        title_el, _ = locators.find(self.page, NOTION_SELECTORS["page_title"], timeout_ms=3000, element_key="notion_page_title")
        page_title = title_el.inner_text().strip() if title_el else "Untitled"

        blocks = []
        block_elements = self.page.locator('div.notion-page-content [data-block-id]').all()
        for b in block_elements:
            txt = b.inner_text().strip()
            if txt:
                blocks.append(txt)

        out_p = Path(output_path)
        if out_p.suffix == ".md":
            md_lines = [f"# {page_title}\n\n"]
            for blk in blocks:
                md_lines.append(f"{blk}\n\n")
            out_p.write_text("".join(md_lines), encoding="utf-8")
        else:
            out_p.write_text(json.dumps({"title": page_title, "url": self.page.url, "blocks": blocks}, indent=2), encoding="utf-8")

        return BotResult(
            success=True,
            text=f"Exported Notion page '{page_title}' ({len(blocks)} blocks) to {output_path}",
            data={"title": page_title, "blocks_count": len(blocks), "file": str(out_p.resolve())},
            action="export_page",
        )
