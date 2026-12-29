"""
Wide Complex Task Execution Test Suite for Specific Web Applications
Tests complex end-to-end tasks across AI, Developer, and Productivity apps:
1. AI Bots (ChatGPT / Claude / Gemini / DeepSeek): Complex code prompt, reasoning isolation, AST validation & self-healing sandbox execution.
2. Developer Bots (Supabase & GitHub): Multi-step project creation modal, dropdown selection, backdrop neutralization & table data extraction.
3. Productivity Bots (Asana & Airtable): Nested quick-create flyout menus, priority dropdown selection, unexpected upgrade modal dismissal, and grid row entry.
4. Autonomous Multi-Model Swarm Consensus: End-to-end consensus generation, sandbox verification, and report production.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from apps.registry import registry
from core.code_cleaner import CodeCleaner
from core.engine.code_healer import CodeHealer
from core.engine.swarm_orchestrator import SwarmConsensusEngine
from core.reasoning_extractor import ReasoningExtractor


@pytest.fixture(scope="module")
def browser_page():
    """Provides a fresh headless Chromium page for complex app testing."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        yield page
        browser.close()


# =============================================================================
# 1. AI Apps: Complex Prompt with Reasoning & AST Self-Healing Sandbox
# =============================================================================

def test_ai_app_complex_prompt_reasoning_and_sandbox_execution(browser_page):
    """
    Simulates a complex AI conversation in ChatGPT/Claude/DeepSeek:
    - User asks for a concurrent LRU Cache with TTL.
    - AI responds with <think> reasoning thoughts, conversational explanation, and Python code.
    - Verifies:
      1. ReasoningExtractor isolates thoughts.
      2. CodeCleaner extracts and AST-validates Python code without conversational noise.
      3. CodeHealer runs sandbox unit tests and validates runtime correctness.
    """
    raw_ai_response = """
    <think>
    The user wants an LRU cache with TTL expiration.
    I should use an OrderedDict or Doubly Linked List with a dict.
    Let's implement it with time.monotonic() and threading.Lock for concurrency.
    I will also include unit tests in the code block.
    </think>
    Here is the production-ready concurrent TTL LRU Cache implementation:

    ```python
    import time
    from collections import OrderedDict
    from threading import Lock

    class TTLCache:
        def __init__(self, capacity: int, default_ttl: float = 60.0):
            self.capacity = capacity
            self.default_ttl = default_ttl
            self.cache = OrderedDict()
            self.lock = Lock()

        def get(self, key):
            with self.lock:
                if key not in self.cache:
                    return None
                val, expiry = self.cache[key]
                if time.monotonic() > expiry:
                    del self.cache[key]
                    return None
                self.cache.move_to_end(key)
                return val

        def set(self, key, value, ttl: float = None):
            with self.lock:
                expiry = time.monotonic() + (ttl if ttl is not None else self.default_ttl)
                if key in self.cache:
                    del self.cache[key]
                elif len(self.cache) >= self.capacity:
                    self.cache.popitem(last=False)
                self.cache[key] = (value, expiry)

    # Verification test
    c = TTLCache(capacity=2, default_ttl=5.0)
    c.set("a", 100)
    c.set("b", 200)
    assert c.get("b") == 200
    assert c.get("a") == 100
    c.set("c", 300)
    assert c.get("a") == 100  # 'b' was evicted because 'a' was recently accessed
    assert c.get("b") is None
    print("SUCCESS: TTL Cache tests passed")
    ```

    You can run this snippet directly. Let me know if you need any adjustments!
    """

    # 1. Isolate reasoning thoughts
    parsed = ReasoningExtractor.extract(raw_ai_response)
    assert "The user wants an LRU cache with TTL" in parsed.reasoning
    assert "<think>" not in parsed.final_text
    assert "</think>" not in parsed.final_text

    # 2. Extract and clean Python AST code
    from bot import extract_code_blocks
    blocks = extract_code_blocks(parsed.final_text)
    assert len(blocks) > 0
    raw_code = blocks[0]["code"]
    cleaned_code = CodeCleaner.clean_python(raw_code)
    assert cleaned_code.startswith("import time")
    assert "class TTLCache" in cleaned_code

    # Verify syntax tree compiles cleanly
    tree = ast.parse(cleaned_code)
    assert tree is not None

    # 3. Sandbox execution & self-healing verification
    valid, stdout, stderr = CodeHealer.validate_and_execute(cleaned_code, language="python")
    assert valid is True, f"EXECUTION FAILED: stderr={stderr!r}, stdout={stdout!r}, code={cleaned_code!r}"
    assert "SUCCESS: TTL Cache tests passed" in stdout


# =============================================================================
# 2. Developer Apps: Supabase Complex Project Modal Flow
# =============================================================================

def test_supabase_complex_modal_flow_with_backdrop_neutralization(browser_page):
    """
    Simulates a complex Supabase dashboard workflow:
    1. Search projects via search input.
    2. Click 'New Project' button.
    3. Modal dialog appears with Project Name, DB Password, and Region.
    4. Fill all fields via OmniController.
    5. A sticky promotion banner appears intercepting the Submit button.
    6. Autonomous remediation neutralizes the banner and confirms submission.
    """
    html = """
    <html>
      <body>
        <div id="supabase-dash">
          <input id="project-search" placeholder="Search projects..." />
          <button id="new-project-btn" onclick="document.getElementById('create-modal').style.display='block';">
            New Project
          </button>
        </div>

        <div id="create-modal" role="dialog" aria-modal="true" style="display:none; position:fixed; top:40px; left:40px; width:450px; background:#fff; z-index:5000; border:1px solid #ccc; padding:20px;">
          <h3>Create a new project</h3>
          <input name="Name" placeholder="Project Name" />
          <input name="Password" type="password" placeholder="Database Password" />
          <select name="Region">
            <option value="us-east-1">US East (N. Virginia)</option>
            <option value="eu-central-1">EU Central (Frankfurt)</option>
            <option value="ap-southeast-1">Asia Pacific (Singapore)</option>
          </select>
          <button type="submit" id="submit-proj-btn" onclick="window.__proj_created = true; document.getElementById('create-modal').style.display='none';">
            Create New Project
          </button>
        </div>

        <!-- Sticky promotion overlay blocking clicks -->
        <div id="promo-overlay" style="position:fixed; bottom:0; left:0; width:100%; height:80px; background:rgba(0,0,0,0.85); color:#fff; z-index:9999;">
          <span>Get 50% off Supabase Pro!</span>
          <button class="close" aria-label="Close" onclick="this.parentElement.remove();">✕</button>
        </div>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__proj_created = false")

    supabase_adapter = registry.get_adapter("supabase")
    bot = supabase_adapter(headless=True)
    bot.page = browser_page

    # 1. Search projects
    res_search = bot.type_text("Search projects...", "production-db")
    assert res_search.success is True

    # 2. Click 'New Project'
    res_click_new = bot.click("New Project")
    assert res_click_new.success is True

    # Verify modal is now visible
    modal_visible = browser_page.evaluate("() => document.getElementById('create-modal').style.display !== 'none'")
    assert modal_visible is True

    # 3. Fill modal fields via OmniController
    fill_ok = bot.omni.handle_modal(
        action="fill",
        fields={
            "Name": "acme-analytics-prod",
            "Password": "SuperSecretPassword123!",
            "Region": "eu-central-1",
        }
    )
    assert fill_ok.success is True

    # 4. Submit modal with autonomous overlay neutralization
    res_sub = bot.click("Create New Project")
    assert res_sub.success is True

    proj_created = browser_page.evaluate("() => window.__proj_created")
    assert proj_created is True


# =============================================================================
# 3. Developer Apps: GitHub Issue Creation with Markdown & Labels
# =============================================================================

def test_github_complex_issue_creation_task(browser_page):
    """
    Simulates a GitHub repository issue creation flow:
    - Navigates to issue form.
    - Types title into issue title input.
    - Types markdown body into comment textarea.
    - Toggles setting / label checkbox.
    - Submits via ResilientActor.
    """
    html = """
    <html>
      <body>
        <form id="issue-form" onsubmit="window.__issue_submitted = true; return false;">
          <input id="issue_title" name="issue[title]" placeholder="Title" />
          <textarea id="issue_body" name="issue[body]" placeholder="Leave a comment"></textarea>
          <div class="labels-section">
            <label>
              <input type="checkbox" id="label-bug" name="label_bug" /> Bug Report
            </label>
          </div>
          <button type="submit" id="submit-issue-btn">Submit new issue</button>
        </form>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__issue_submitted = false")

    github_adapter = registry.get_adapter("github")
    bot = github_adapter(headless=True)
    bot.page = browser_page

    # 1. Fill title
    r1 = bot.type_text("Title", "Critical: Memory leak in worker pool")
    assert r1.success is True

    # 2. Fill body
    r2 = bot.type_text("Leave a comment", "### Description\nObserved 2GB uncollected memory after 10k tasks.")
    assert r2.success is True

    # 3. Toggle label
    r3 = bot.toggle_setting("Bug Report", enable=True)
    assert r3.success is True

    # 4. Submit
    r4 = bot.click("Submit new issue")
    assert r4.success is True

    submitted = browser_page.evaluate("() => window.__issue_submitted")
    assert submitted is True


# =============================================================================
# 4. Productivity Apps: Asana Quick-Create with Obstacle Remediation
# =============================================================================

def test_asana_complex_quick_create_with_obstacle_remediation(browser_page):
    """
    Simulates Asana task creation with an unexpected modal obstruction:
    1. Click Quick Create button.
    2. Menu dropdown appears with 'Task'.
    3. Unexpected 'Trial Expiring' alert modal pops up.
    4. ResilientActor diagnoses the blocking alert modal, dismisses it, and finishes task creation!
    """
    html = """
    <html>
      <body>
        <button id="asana-create" aria-label="Create Task or Project" onclick="document.getElementById('task-drawer').style.display='block';">
          Create
        </button>

        <div id="task-drawer" style="display:none; position:fixed; top:20px; left:20px; width:400px; background:#fff; padding:15px; border:1px solid #ccc;">
          <input id="asana-task-name" placeholder="Task name" />
          <button id="save-task-btn" onclick="window.__task_saved = true; document.getElementById('task-drawer').style.display='none';">
            Create task
          </button>
        </div>

        <!-- Blocking Trial Expiring Modal -->
        <div id="trial-alert" role="alertdialog" aria-modal="true" style="position:fixed; top:0; left:0; width:100%; height:100%; background:rgba(0,0,0,0.5); z-index:9000;">
          <div style="margin:100px auto; width:300px; background:#fff; padding:20px;">
            <h3>Your Asana Trial is Expiring!</h3>
            <button class="close" aria-label="Close" onclick="document.getElementById('trial-alert').remove();">Remind Me Later</button>
          </div>
        </div>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__task_saved = false")

    asana_adapter = registry.get_adapter("asana")
    bot = asana_adapter(headless=True)
    bot.page = browser_page

    # ResilientActor will detect the alertdialog obscuring the button, dismiss it, and click 'Create'
    r1 = bot.click("Create")
    assert r1.success is True

    # Type task name
    r2 = bot.type_text("Task name", "Implement Enterprise SSO Integration")
    assert r2.success is True

    # Save task
    r3 = bot.click("Create task")
    assert r3.success is True

    task_saved = browser_page.evaluate("() => window.__task_saved")
    assert task_saved is True


# =============================================================================
# 5. Productivity Apps: Airtable Multi-Column Grid Editing
# =============================================================================

def test_airtable_grid_row_editing(browser_page):
    """
    Simulates Airtable grid record entry:
    - Selects row cells by column name.
    - Edits record text and priority dropdown.
    """
    html = """
    <html>
      <body>
        <table id="airtable-grid">
          <thead>
            <tr><th>Task Name</th><th>Status</th><th>Owner</th></tr>
          </thead>
          <tbody>
            <tr id="row-1">
              <td><input class="cell-task" placeholder="Task Name" value="" /></td>
              <td>
                <select name="Status" class="cell-status">
                  <option value="Todo">Todo</option>
                  <option value="In Progress">In Progress</option>
                  <option value="Done">Done</option>
                </select>
              </td>
              <td><input class="cell-owner" placeholder="Owner" value="" /></td>
            </tr>
          </tbody>
        </table>
        <button id="airtable-save" onclick="window.__airtable_saved = true">Save Record</button>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__airtable_saved = false")

    airtable_adapter = registry.get_adapter("airtable")
    bot = airtable_adapter(headless=True)
    bot.page = browser_page

    r1 = bot.type_text("Task Name", "Q4 Security Penetration Audit")
    assert r1.success is True

    r2 = bot.select_option("Status", "In Progress")
    assert r2.success is True

    r3 = bot.type_text("Owner", "Security Team")
    assert r3.success is True

    r4 = bot.click("Save Record")
    assert r4.success is True

    saved = browser_page.evaluate("() => window.__airtable_saved")
    assert saved is True


# =============================================================================
# 6. Autonomous Swarm Consensus Engine Across Models
# =============================================================================

def test_autonomous_swarm_consensus_validation(tmp_path: Path):
    """
    Verifies SwarmConsensusEngine benchmarking two candidate implementations,
    scoring AST validity, running automated unit tests in sandbox, and selecting winner.
    """
    prompt = "Write a Python function to check if a binary tree is symmetric."

    # Model A: Valid symmetric tree checker
    solution_a = """
class TreeNode:
    def __init__(self, val=0, left=None, right=None):
        self.val = val
        self.left = left
        self.right = right

def isSymmetric(root: TreeNode) -> bool:
    if not root:
        return True
    def is_mirror(t1, t2):
        if not t1 and not t2:
            return True
        if not t1 or not t2:
            return False
        return (t1.val == t2.val and
                is_mirror(t1.left, t2.right) and
                is_mirror(t1.right, t2.left))
    return is_mirror(root.left, root.right)

# Test cases
assert isSymmetric(None) is True
t = TreeNode(1, TreeNode(2), TreeNode(2))
assert isSymmetric(t) is True
t_asym = TreeNode(1, TreeNode(2), TreeNode(3))
assert isSymmetric(t_asym) is False
print("ALL_TESTS_PASSED")
"""

    # Model B: Buggy solution with runtime crash
    solution_b = """
def isSymmetric(root):
    return root.left.val == root.right.val # Crashes on None root
"""

    candidates = {
        "chatgpt": solution_a,
        "claude": solution_b,
    }

    report = SwarmConsensusEngine.evaluate_and_synthesize(
        prompt=prompt,
        candidates=candidates,
        language="python",
        output_dir=tmp_path,
    )

    assert report.recommended_model == "chatgpt"
    assert "isSymmetric" in report.best_code
    assert report.report_path.exists()
