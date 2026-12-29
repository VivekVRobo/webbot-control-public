"""
GitHub Production Automation Adapter
Provides full-capability browser automation for https://github.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import ClassVar
from urllib.parse import quote_plus

from apps.developer.github.selectors import GITHUB_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

log = logging.getLogger("bot.github")


class GitHubBot(BaseWebAppBot):
    """Production automation adapter for GitHub."""

    app_id = "github"
    app_name = "GitHub"
    category = "developer"
    default_url = "https://github.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.DATA_SCRAPE,
        BotCapability.CODE_SEARCH,
        BotCapability.ISSUE_TRACKING,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        is_login = "/login" in current_url

        if not is_login:
            login_marker, _ = locators.find(self.page, GITHUB_SELECTORS["login_screen_markers"], timeout_ms=800, element_key="github_login_screen_markers")
            if login_marker and login_marker.count() > 0:
                is_login = True

        # Extract logged in username from GitHub's native meta tag
        username = ""
        try:
            user_meta = self.page.locator('meta[name="user-login"]')
            if user_meta.count() > 0:
                username = user_meta.first.get_attribute("content") or ""
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        auth_indicator, _ = locators.find(self.page, GITHUB_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="github_auth_indicators")
        has_auth_dom = auth_indicator is not None and auth_indicator.count() > 0

        # Strict authentication determination
        authenticated = (not is_login) and (bool(username) or has_auth_dom)

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "username": username if authenticated else None,
                "is_login_page": is_login,
                "has_auth_dom": has_auth_dom,
                "is_guest_mode": (not is_login) and (not authenticated),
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
            print("   Please sign in to GitHub in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying authentication...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ GitHub verified for user: @{status.details.get('username') or 'authenticated'}")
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

        if action in ("view_repo", "repo"):
            repo = kwargs.get("repo") or kwargs.get("payload") or ""
            return self._view_repo(repo)

        elif action in ("list_issues", "issues"):
            repo = kwargs.get("repo") or kwargs.get("payload") or ""
            state = kwargs.get("state", "open")
            return self._list_issues(repo, state=state)

        elif action in ("search_repos", "search"):
            query = kwargs.get("query") or kwargs.get("payload") or ""
            return self._search_repos(query)

        elif action == "create_issue":
            repo = kwargs.get("repo") or ""
            title = kwargs.get("title") or kwargs.get("payload") or ""
            body = kwargs.get("body") or kwargs.get("message") or ""
            return self._create_issue(repo, title, body)

        elif action == "export_issues":
            repo = kwargs.get("repo") or kwargs.get("payload") or ""
            out_file = kwargs.get("output_path", f"{repo.replace('/', '_')}_issues.json")
            return self._export_issues(repo, out_file)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _view_repo(self, repo: str) -> BotResult:
        """Fetches repository details (stars, forks, description)."""
        target_url = repo if repo.startswith("http") else f"https://github.com/{repo.strip('/')}"
        self.page.goto(target_url, wait_until="domcontentloaded")
        time.sleep(1.5)

        # Detect 404 / Missing Repository
        title = (self.page.title() or "").lower()
        if "page not found" in title or "404" in title:
            return BotResult(
                success=False,
                error=f"Repository '{repo}' does not exist on GitHub (HTTP 404 Not Found)",
                data={"repo": repo, "url": target_url},
                action="view_repo",
            )

        about_el, _ = locators.find(self.page, GITHUB_SELECTORS["repo_about"], timeout_ms=2000, element_key="github_repo_about")
        stars_el, _ = locators.find(self.page, GITHUB_SELECTORS["repo_stars"], timeout_ms=2000, element_key="github_repo_stars")
        forks_el, _ = locators.find(self.page, GITHUB_SELECTORS["repo_forks"], timeout_ms=2000, element_key="github_repo_forks")

        about = about_el.inner_text().strip() if about_el else "No description"
        stars = stars_el.inner_text().strip() if stars_el else "0"
        forks = forks_el.inner_text().strip() if forks_el else "0"

        text_summary = f"📦 {target_url}\n⭐ Stars: {stars}  │  🍴 Forks: {forks}\n📝 Description: {about}"
        return BotResult(
            success=True,
            text=text_summary,
            data={"repo": repo, "url": target_url, "stars": stars, "forks": forks, "description": about},
            action="view_repo",
        )

    def _list_issues(self, repo: str, state: str = "open") -> BotResult:
        """Scrapes issues list for a repository."""
        base_url = repo if repo.startswith("http") else f"https://github.com/{repo.strip('/')}"
        target_url = f"{base_url}/issues" if state == "open" else f"{base_url}/issues?q=is%3Aissue+is%3A{state}"
        self.page.goto(target_url, wait_until="domcontentloaded")

        # Detect 404 / Missing Repository
        title = (self.page.title() or "").lower()
        if "page not found" in title or "404" in title:
            return BotResult(
                success=False,
                error=f"Repository '{repo}' does not exist on GitHub (HTTP 404 Not Found)",
                data={"repo": repo, "url": target_url},
                action="list_issues",
            )
        try:
            self.page.wait_for_selector('h3 a', timeout=6000)
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        issue_links = self.page.locator('h3 a[href*="/issues/"], a[id^="issue_"]').all()
        issues = []
        for a in issue_links[:25]:
            try:
                title = a.inner_text().strip()
                href = a.get_attribute("href") or ""
                if not href or href.endswith(("/issues", "/new")):
                    continue
                num = href.split("/")[-1]
                full_url = href if href.startswith("http") else f"https://github.com{href}"
                issues.append({
                    "number": num,
                    "title": title,
                    "url": full_url,
                })
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        lines = [f"Found {len(issues)} {state} issues for {repo}:"]
        for it in issues[:15]:
            lines.append(f"  #{it['number']:<5} {it['title'][:65]}")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"repo": repo, "state": state, "issues": issues, "count": len(issues)},
            action="list_issues",
        )

    def _search_repos(self, query: str) -> BotResult:
        """Searches GitHub repositories by query string."""
        url = f"https://github.com/search?q={quote_plus(str(query))}&type=repositories"
        self.page.goto(url, wait_until="domcontentloaded")
        time.sleep(2.0)

        results = []
        repo_links = self.page.locator('div[data-testid="results-list"] div.search-title a, div.repo-list-item a').all()
        for link in repo_links[:10]:
            href = link.get_attribute("href") or ""
            txt = link.inner_text().strip()
            if href and "/" in href.strip("/"):
                results.append({"name": txt, "url": f"https://github.com{href}" if href.startswith("/") else href})

        lines = [f"Search results for '{query}':"]
        for r in results:
            lines.append(f"  • {r['name']} ({r['url']})")

        return BotResult(
            success=True,
            text="\n".join(lines),
            data={"query": query, "results": results},
            action="search_repos",
        )

    def _create_issue(self, repo: str, title: str, body: str) -> BotResult:
        """Creates a new issue with post-condition verification."""
        health = self.health_check()
        if not health.authenticated:
            return BotResult(
                success=False,
                error="Cannot create issue: GitHub session is not authenticated. Run 'python bot.py github login' first.",
                action="create_issue",
            )

        new_issue_url = f"https://github.com/{repo.strip('/')}/issues/new"
        self.page.goto(new_issue_url, wait_until="domcontentloaded")
        time.sleep(2.0)

        title_input, _ = locators.find(self.page, GITHUB_SELECTORS["issue_title_input"], timeout_ms=5000, element_key="github_issue_title_input")
        body_textarea, _ = locators.find(self.page, GITHUB_SELECTORS["issue_body_textarea"], timeout_ms=5000, element_key="github_issue_body_textarea")

        if not title_input or not body_textarea:
            return BotResult(
                success=False,
                error=f"Could not locate issue input fields at {new_issue_url}. Repo may have issue templates or restricted permissions.",
                action="create_issue",
            )

        title_input.click()
        HumanMovement.type_text(title_input, title)
        time.sleep(0.3)

        body_textarea.click()
        HumanMovement.type_text(body_textarea, body)
        time.sleep(0.5)

        submit_btn, _ = locators.find(self.page, GITHUB_SELECTORS["submit_issue_button"], timeout_ms=3000, element_key="github_submit_issue_button")
        if not submit_btn or not submit_btn.is_enabled():
            return BotResult(success=False, error="Submit button is disabled or not found.", action="create_issue")

        submit_btn.click()
        time.sleep(3.0)

        # Post-condition verification: check that URL is now /issues/<number>
        current_url = self.page.url
        if "/issues/" in current_url and not current_url.endswith("/new"):
            issue_num = current_url.split("/")[-1]
            return BotResult(
                success=True,
                text=f"✅ Created issue #{issue_num} on {repo}: {current_url}",
                data={"url": current_url, "issue_number": issue_num},
                action="create_issue",
            )

        return BotResult(
            success=False,
            error=f"Issue creation verification failed. Active URL did not transition to created issue: {current_url}",
            action="create_issue",
        )

    def _export_issues(self, repo: str, output_path: str) -> BotResult:
        res = self._list_issues(repo, state="all")
        issues = res.data.get("issues", [])
        out_p = Path(output_path)
        out_p.write_text(json.dumps({"repo": repo, "issues": issues}, indent=2), encoding="utf-8")
        return BotResult(
            success=True,
            text=f"Exported {len(issues)} issues to {output_path}",
            data={"file": str(out_p.resolve()), "count": len(issues)},
            action="export_issues",
        )
