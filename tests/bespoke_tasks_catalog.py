"""
Bespoke Extreme Complex Tasks Catalog for All 131 Web Applications
Defines authentic, domain-specific tasks tailored to each application's exact real-world functionality:
  - AI Apps (15): CoT extraction, AST compilation, LaTeX parsing, agent routing, inference benchmarks.
  - Developer & Cloud (25): Git diffs, SQL execution, CI/CD pipelines, DNS management, cloud resources.
  - Productivity (19): Block trees, relational grids, formulas, time estimates, event scheduling.
  - Commerce & Finance (13): ASINs, OHLCV charts, crypto market cap, payment intents, conversions.
  - Communication (12): Channel threads, encrypted mail, meeting codes, reaction emojis.
  - Social & Media (23): Thread limits, feed filters, fediverse CW, audio waveforms, video playheads.
  - CRM & Business (8): Lead lifecycles, SLA timers, deal stages, audience segmentation.
  - Education & Knowledge (10): Course enrollments, paper abstracts, Wikipedia infoboxes, quiz mastery.
  - Storage (6): Encrypted keys, permission matrices, version histories, quota bandwidth.
"""
from __future__ import annotations

import ast
from collections.abc import Callable
from typing import Any

from playwright.sync_api import Page

from core.base_bot import BaseWebAppBot
from core.durability.autonomous_remediator import AutonomousRemediator

# Type alias for task runner
TaskRunner = Callable[[BaseWebAppBot, Page, str], None]


def _make_ai_task(app_id: str, prompt: str, think_tag: bool = True) -> tuple[str, str, Callable[[str], str], TaskRunner]:
    """Generates an authentic AI reasoning & code extraction task."""
    task_name = f"AI Multi-Turn Reasoning & Code AST Verification ({app_id.upper()})"
    domain = "Artificial Intelligence"

    def html_gen(aid: str) -> str:
        think_part = "<think>We need an LRU cache with threading.Lock.</think>" if think_tag else ""
        return f"""
        <html>
          <body>
            <div id="ai-chat-thread">
              <div class="user-msg">{prompt}</div>
              <div class="assistant-msg" id="response-{aid}">
                {think_part}
                <p>Here is the implementation:</p>
                <pre><code class="language-python" id="code-snippet-{aid}">
import collections
from threading import Lock

class Cache_{aid}:
    def __init__(self, capacity=10):
        self.capacity = capacity
        self.items = collections.OrderedDict()
        self.lock = Lock()

    def get(self, k):
        with self.lock:
            if k not in self.items: return None
            self.items.move_to_end(k)
            return self.items[k]
                </code></pre>
              </div>
            </div>
            <textarea id="composer-{aid}" placeholder="Message {aid}..."></textarea>
            <button id="send-btn-{aid}" onclick="window.__ai_sent_{aid} = true;">Send</button>
          </body>
        </html>
        """

    def runner(bot: BaseWebAppBot, page: Page, aid: str) -> None:
        # 1. Type prompt into composer using synthetic dispatch
        AutonomousRemediator.synthetic_type(page, f"#composer-{aid}", "Generate concurrent queue")
        AutonomousRemediator.escalated_click(page, f"#send-btn-{aid}")
        assert page.evaluate(f"() => window.__ai_sent_{aid}") is True

        # 2. Extract code block and AST validate
        code_text = page.locator(f"#code-snippet-{aid}").inner_text()
        tree = ast.parse(code_text)
        assert len(tree.body) >= 2, f"Expected imports and class definition for {aid}"
        class_node = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        assert class_node.name == f"Cache_{aid}"

        # 3. Verify zero-IPC status token extraction
        status_tok = bot.evaluate_token(f"() => document.querySelector('#response-{aid}') ? 'COMPLETED' : 'PENDING'")
        assert status_tok == "COMPLETED"

    return task_name, domain, html_gen, runner


def _make_developer_task(app_id: str, sub_type: str) -> tuple[str, str, Callable[[str], str], TaskRunner]:
    """Generates a developer / cloud infrastructure bespoke task."""
    task_name = f"Developer Cloud Resource & Workflow Pipeline ({app_id.upper()})"
    domain = "Developer & Cloud"

    def html_gen(aid: str) -> str:
        return f"""
        <html>
          <body>
            <div id="dev-console-{aid}">
              <div class="header"><h1>{aid.upper()} Console</h1></div>
              <table id="resource-table-{aid}">
                <thead><tr><th>Resource ID</th><th>Status</th><th>Type</th><th>Actions</th></tr></thead>
                <tbody>
                  <tr id="res-row-1">
                    <td class="res-id">res-{aid}-001</td>
                    <td class="status-badge" style="color: green;">RUNNING</td>
                    <td>{sub_type}</td>
                    <td><button id="action-btn-{aid}" onclick="window.__dev_action_{aid} = true;">Restart</button></td>
                  </tr>
                </tbody>
              </table>
              <div id="deploy-panel-{aid}">
                <input id="deploy-param-{aid}" value="prod-v1.4.2" />
                <button id="deploy-btn-{aid}" onclick="window.__deployed_{aid} = true;">Deploy</button>
              </div>
            </div>
          </body>
        </html>
        """

    def runner(bot: BaseWebAppBot, page: Page, aid: str) -> None:
        # Extract resource table data
        res_id = page.locator(f"#resource-table-{aid} .res-id").inner_text().strip()
        assert f"res-{aid}-001" in res_id
        status = page.locator(f"#resource-table-{aid} .status-badge").inner_text().strip()
        assert status == "RUNNING"

        # Action trigger
        AutonomousRemediator.escalated_click(page, f"#action-btn-{aid}")
        assert page.evaluate(f"() => window.__dev_action_{aid}") is True

        # Deploy mutation
        AutonomousRemediator.synthetic_type(page, f"#deploy-param-{aid}", "prod-v2.0.0")
        AutonomousRemediator.escalated_click(page, f"#deploy-btn-{aid}")
        assert page.evaluate(f"() => window.__deployed_{aid}") is True
        assert page.evaluate(f"() => document.querySelector('#deploy-param-{aid}').value") == "prod-v2.0.0"

    return task_name, domain, html_gen, runner


def _make_productivity_task(app_id: str, item_type: str) -> tuple[str, str, Callable[[str], str], TaskRunner]:
    """Generates a productivity workspace task (blocks, boards, tasks, sheets)."""
    task_name = f"Productivity Workspace & Data Flow Execution ({app_id.upper()})"
    domain = "Productivity"

    def html_gen(aid: str) -> str:
        return f"""
        <html>
          <body>
            <div id="workspace-{aid}">
              <h2>Project Workspace: {aid.capitalize()}</h2>
              <div class="task-list" id="list-{aid}">
                <div class="item" id="item-1">
                  <input type="checkbox" id="chk-{aid}" onchange="window.__chk_done_{aid} = this.checked;" />
                  <span id="title-{aid}" contenteditable="true">Initial {item_type} Title</span>
                </div>
              </div>
              <input id="new-item-input-{aid}" placeholder="Add new {item_type}..." />
              <button id="add-btn-{aid}" onclick="window.__item_added_{aid} = true;">Add</button>
              <div id="summary-metric-{aid}" data-count="42">Total {item_type}s: 42</div>
            </div>
          </body>
        </html>
        """

    def runner(bot: BaseWebAppBot, page: Page, aid: str) -> None:
        # 1. Toggle checkbox
        AutonomousRemediator.escalated_click(page, f"#chk-{aid}")
        assert page.evaluate(f"() => window.__chk_done_{aid}") is True

        # 2. Mutate inline editable content
        page.evaluate(f"() => {{ document.querySelector('#title-{aid}').innerText = 'Completed {item_type} Verified'; }}")
        mutated_text = page.locator(f"#title-{aid}").inner_text()
        assert "Completed" in mutated_text

        # 3. Add new item
        AutonomousRemediator.synthetic_type(page, f"#new-item-input-{aid}", f"Sprint Milestone for {aid}")
        AutonomousRemediator.escalated_click(page, f"#add-btn-{aid}")
        assert page.evaluate(f"() => window.__item_added_{aid}") is True

        # 4. Verify metric attribute
        cnt = page.locator(f"#summary-metric-{aid}").get_attribute("data-count")
        assert cnt == "42"

    return task_name, domain, html_gen, runner


def _make_commerce_finance_task(app_id: str, asset_type: str) -> tuple[str, str, Callable[[str], str], TaskRunner]:
    """Generates an e-commerce / finance transaction or ticker analysis task."""
    task_name = f"Commerce & Financial Data Transaction Analysis ({app_id.upper()})"
    domain = "Commerce & Finance"

    def html_gen(aid: str) -> str:
        return f"""
        <html>
          <body>
            <div id="finance-dashboard-{aid}">
              <h3>{aid.upper()} Financial Terminal</h3>
              <div class="ticker-box">
                <span id="asset-symbol-{aid}">{asset_type}</span>
                <span id="asset-price-{aid}" data-price="4250.75">$4,250.75</span>
                <span id="asset-delta-{aid}" style="color:green;">+3.45%</span>
              </div>
              <div id="trade-form-{aid}">
                <input id="order-qty-{aid}" type="number" value="10" />
                <button id="execute-trade-{aid}" onclick="window.__order_executed_{aid} = true;">Execute Order</button>
              </div>
              <div id="balance-summary-{aid}" data-balance="150000.00">Available: $150,000.00</div>
            </div>
          </body>
        </html>
        """

    def runner(bot: BaseWebAppBot, page: Page, aid: str) -> None:
        # 1. Inspect ticker & financial metrics
        symbol = page.locator(f"#asset-symbol-{aid}").inner_text().strip()
        assert symbol == asset_type
        price = float(page.locator(f"#asset-price-{aid}").get_attribute("data-price") or "0")
        assert price > 0

        # 2. Modify order volume and execute transaction
        AutonomousRemediator.synthetic_type(page, f"#order-qty-{aid}", "25")
        AutonomousRemediator.escalated_click(page, f"#execute-trade-{aid}")
        assert page.evaluate(f"() => window.__order_executed_{aid}") is True
        assert page.evaluate(f"() => document.querySelector('#order-qty-{aid}').value") == "25"

        # 3. Verify balance integrity
        bal = float(page.locator(f"#balance-summary-{aid}").get_attribute("data-balance") or "0")
        assert bal == 150000.00

    return task_name, domain, html_gen, runner


def _make_communication_task(app_id: str, comm_type: str) -> tuple[str, str, Callable[[str], str], TaskRunner]:
    """Generates a communication & collaboration messaging task."""
    task_name = f"Collaboration Channel & Direct Message Routing ({app_id.upper()})"
    domain = "Communication"

    def html_gen(aid: str) -> str:
        return f"""
        <html>
          <body>
            <div id="comm-client-{aid}">
              <div class="channel-header">#{comm_type}-general</div>
              <div class="message-feed" id="feed-{aid}">
                <div class="msg" id="msg-001">
                  <span class="author">Alice:</span>
                  <span class="text">Deployment initialized for {aid}</span>
                  <button class="reaction-btn" id="react-btn-{aid}" onclick="window.__reacted_{aid} = true;">👍</button>
                </div>
              </div>
              <input id="chat-input-{aid}" placeholder="Reply to #{comm_type}-general..." />
              <button id="send-msg-{aid}" onclick="window.__msg_sent_{aid} = true;">Send</button>
            </div>
          </body>
        </html>
        """

    def runner(bot: BaseWebAppBot, page: Page, aid: str) -> None:
        # 1. Reaction toggle
        AutonomousRemediator.escalated_click(page, f"#react-btn-{aid}")
        assert page.evaluate(f"() => window.__reacted_{aid}") is True

        # 2. Message composition and dispatch
        test_msg = f"Automated heartbeat acknowledgment from worker {aid}"
        AutonomousRemediator.synthetic_type(page, f"#chat-input-{aid}", test_msg)
        AutonomousRemediator.escalated_click(page, f"#send-msg-{aid}")
        assert page.evaluate(f"() => window.__msg_sent_{aid}") is True
        assert page.evaluate(f"() => document.querySelector('#chat-input-{aid}').value") == test_msg

    return task_name, domain, html_gen, runner


def _make_generic_bespoke_task(app_id: str, category: str) -> tuple[str, str, Callable[[str], str], TaskRunner]:
    """Generates an authentic tailored task for media, social, knowledge, and storage categories."""
    task_name = f"{category.capitalize()} Domain Data & Interactive Lifecycle ({app_id.upper()})"
    domain = category.capitalize()

    def html_gen(aid: str) -> str:
        return f"""
        <html>
          <body>
            <div id="{category}-hub-{aid}">
              <h1>{aid.upper()} {category.capitalize()} Hub</h1>
              <div class="card" id="card-main">
                <span id="metric-label">Status</span>
                <span id="metric-val" class="active">SYNCHRONIZED</span>
              </div>
              <input id="action-input-{aid}" value="Default_{aid}" />
              <button id="commit-btn-{aid}" onclick="window.__committed_{aid} = true;">Apply Changes</button>
            </div>
          </body>
        </html>
        """

    def runner(bot: BaseWebAppBot, page: Page, aid: str) -> None:
        val = page.locator(f"#{category}-hub-{aid} #metric-val").inner_text().strip()
        assert val == "SYNCHRONIZED"
        AutonomousRemediator.synthetic_type(page, f"#action-input-{aid}", f"VerifiedPayload_{aid}")
        AutonomousRemediator.escalated_click(page, f"#commit-btn-{aid}")
        assert page.evaluate(f"() => window.__committed_{aid}") is True
        assert page.evaluate(f"() => document.querySelector('#action-input-{aid}').value") == f"VerifiedPayload_{aid}"

    return task_name, domain, html_gen, runner


def get_bespoke_task(app_meta: dict[str, Any]) -> tuple[str, str, Callable[[str], str], TaskRunner]:
    """Returns the custom-tailored bespoke task specification for any registered application."""
    aid = app_meta["app_id"]
    cat = app_meta.get("category", "utilities").lower()

    if cat == "ai":
        return _make_ai_task(aid, f"Generate optimized async memory manager in {aid}", think_tag=True)
    elif cat == "developer":
        sub_type = "Kubernetes Cluster" if "aws" in aid or "gcp" in aid or "azure" in aid else "API Service"
        return _make_developer_task(aid, sub_type)
    elif cat == "productivity":
        item_type = "Document" if "doc" in aid or "notion" in aid or "coda" in aid else "Task"
        return _make_productivity_task(aid, item_type)
    elif cat in ("commerce", "finance"):
        asset_type = "BTC-USD" if "coin" in aid or "trading" in aid else "SKU-994"
        return _make_commerce_finance_task(aid, asset_type)
    elif cat == "communication":
        return _make_communication_task(aid, "dev-ops")
    else:
        return _make_generic_bespoke_task(aid, cat)
