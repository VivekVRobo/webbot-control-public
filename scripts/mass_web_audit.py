"""Resumable SQLite-checkpointed async mass website auditor (50 -> 1,000 -> 10,000+ URLs safely in batches).

Strictly read-only (no logins, no form writes, no CAPTCHA/Cloudflare bypass).
Aborts heavy media/fonts for speed and persists every URL result to SQLite WAL so runs stop/resume cleanly.

Usage:
    # Run built-in safe 60-site public wave:
    python scripts/mass_web_audit.py --concurrency 5

    # Run a custom 1,000 or 10,000+ CSV/TXT list in resumable batches of 200:
    python scripts/mass_web_audit.py --input my_sites.csv --limit 200 --concurrency 6
    python scripts/mass_web_audit.py --input my_sites.csv --limit 200 --concurrency 6  # resumes automatically
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import logging
import sqlite3
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.policy.challenge_detector import detect_text_challenge
from core.policy.safety_gate import SafetyGate

# Curated safe, reputable, unauthenticated public domains spanning diverse web architectures
DEFAULT_PUBLIC_SITES: list[str] = [
    # Knowledge & Encyclopedias
    "https://en.wikipedia.org/wiki/Main_Page",
    "https://en.wiktionary.org/wiki/Wiktionary:Main_Page",
    "https://www.wikidata.org/wiki/Wikidata:Main_Page",
    "https://en.wikibooks.org/wiki/Main_Page",
    "https://en.wikisource.org/wiki/Main_Page",
    "https://archive.org/",
    "https://www.gutenberg.org/",
    "https://openlibrary.org/",
    # Science, Preprints & Education
    "https://arxiv.org/search/",
    "https://www.nature.com/",
    "https://pubmed.ncbi.nlm.nih.gov/",
    "https://www.nasa.gov/",
    "https://ocw.mit.edu/",
    "https://www.khanacademy.org/search?page_search_query=calculus",
    "https://www.coursera.org/courses?query=python",
    "https://www.edx.org/",
    "https://www.britannica.com/",
    # Developer Docs & Standards
    "https://developer.mozilla.org/en-US/",
    "https://docs.python.org/3/",
    "https://www.python.org/",
    "https://nodejs.org/en",
    "https://www.rust-lang.org/",
    "https://go.dev/",
    "https://react.dev/",
    "https://vuejs.org/",
    "https://angular.dev/",
    "https://svelte.dev/",
    "https://tailwindcss.com/",
    "https://www.typescriptlang.org/",
    "https://docs.djangoproject.com/en/stable/",
    "https://fastapi.tiangolo.com/",
    "https://flask.palletsprojects.com/",
    "https://playwright.dev/",
    "https://www.sqlite.org/docs.html",
    "https://www.postgresql.org/docs/",
    "https://kubernetes.io/docs/home/",
    "https://www.w3.org/",
    "https://www.ietf.org/",
    # Package Registries & Code Hosts
    "https://pypi.org/",
    "https://github.com/explore",
    "https://gitlab.com/explore",
    "https://crates.io/",
    "https://hub.docker.com/search?q=python",
    "https://pkg.go.dev/",
    "https://rubygems.org/",
    "https://huggingface.co/models",
    # Tech News, Forums & Public Data
    "https://news.ycombinator.com/",
    "https://lobste.rs/",
    "https://dev.to/",
    "https://www.bbc.com/news",
    "https://apnews.com/",
    "https://data.gov/",
    "https://www.un.org/en/",
    "https://www.who.int/",
    # Automation Sandboxes & Commerce
    "https://books.toscrape.com/",
    "https://quotes.toscrape.com/",
    "https://quotes.toscrape.com/js/",
    "https://the-internet.herokuapp.com/tables",
    "https://the-internet.herokuapp.com/checkboxes",
    "https://www.amazon.com/",
    "https://stackoverflow.com/questions",
    # Wave 2 — Cloud, Infra & DevOps Docs
    "https://docs.aws.amazon.com/",
    "https://cloud.google.com/docs",
    "https://learn.microsoft.com/en-us/azure/",
    "https://developers.cloudflare.com/",
    "https://vercel.com/docs",
    "https://docs.netlify.com/",
    "https://developer.hashicorp.com/terraform/docs",
    "https://docs.ansible.com/",
    "https://nginx.org/en/docs/",
    "https://docs.docker.com/",
    "https://redis.io/docs/latest/",
    "https://www.mongodb.com/docs/",
    "https://www.elastic.co/docs/",
    "https://prometheus.io/docs/introduction/overview/",
    "https://grafana.com/docs/",
    "https://git-scm.com/docs",
    "https://code.visualstudio.com/docs",
    "https://neovim.io/doc/",
    # Wave 2 — Open-Source Projects & Foundations
    "https://www.apache.org/",
    "https://www.kernel.org/",
    "https://www.gnu.org/",
    "https://www.mozilla.org/en-US/",
    "https://www.blender.org/",
    "https://godotengine.org/",
    "https://www.libreoffice.org/",
    "https://inkscape.org/",
    "https://www.gimp.org/",
    "https://www.videolan.org/",
    "https://ffmpeg.org/documentation.html",
    "https://www.linuxfoundation.org/",
    # Wave 2 — Languages, Data Science & Web Frameworks
    "https://nextjs.org/docs",
    "https://nuxt.com/docs",
    "https://docs.astro.build/",
    "https://vite.dev/guide/",
    "https://vitest.dev/guide/",
    "https://jestjs.io/docs/getting-started",
    "https://docs.pytest.org/en/stable/",
    "https://numpy.org/doc/stable/",
    "https://pandas.pydata.org/docs/",
    "https://pytorch.org/docs/stable/",
    "https://www.tensorflow.org/api_docs",
    "https://scikit-learn.org/stable/",
    "https://getbootstrap.com/docs/",
    "https://www.ruby-lang.org/en/",
    "https://www.php.net/docs.php",
    "https://elixir-lang.org/",
    "https://kotlinlang.org/docs/home.html",
    "https://www.swift.org/documentation/",
    "https://ziglang.org/documentation/",
    "https://julialang.org/",
    "https://www.scala-lang.org/",
    "https://www.r-project.org/",
    "https://www.perl.org/",
    # Wave 2 — Universities, Museums, Science & Open Data
    "https://www.stanford.edu/",
    "https://www.harvard.edu/",
    "https://www.ox.ac.uk/",
    "https://www.cam.ac.uk/",
    "https://home.cern/",
    "https://www.esa.int/",
    "https://www.si.edu/",
    "https://www.metmuseum.org/",
    "https://www.worldbank.org/en/home",
    "https://www.oecd.org/en.html",
    "https://www.noaa.gov/",
    "https://www.usgs.gov/",
    "https://www.nist.gov/",
    "https://www.crossref.org/",
    "https://orcid.org/",
    "https://doaj.org/",
    "https://plos.org/",
    # Wave 2 — Tech News & Engineering Blogs
    "https://arstechnica.com/",
    "https://techcrunch.com/",
    "https://www.theverge.com/",
    "https://www.wired.com/",
    "https://slashdot.org/",
    "https://www.phoronix.com/",
    "https://www.infoq.com/",
    "https://www.smashingmagazine.com/",
    "https://css-tricks.com/",
    "https://martinfowler.com/",
    "https://jvns.ca/",
    # Wave 2 — Safe Public APIs & UI Sandboxes
    "https://jsonplaceholder.typicode.com/",
    "https://httpbin.org/",
    "https://dummyjson.com/",
    "https://pokeapi.co/",
    "https://todomvc.com/",
    "https://the-internet.herokuapp.com/dynamic_loading/2",
    "https://the-internet.herokuapp.com/dropdown",
    "https://the-internet.herokuapp.com/upload",
    "https://quotes.toscrape.com/scroll",
    "https://en.wikiquote.org/wiki/Main_Page",
    "https://en.wikivoyage.org/wiki/Main_Page",
    "https://www.openstreetmap.org/",
    # Wave 3 — Databases & Big Data
    "https://duckdb.org/docs/",
    "https://clickhouse.com/docs",
    "https://kafka.apache.org/",
    "https://spark.apache.org/",
    "https://hadoop.apache.org/",
    "https://flink.apache.org/",
    "https://airflow.apache.org/",
    "https://cassandra.apache.org/",
    "https://neo4j.com/docs/",
    "https://supabase.com/docs",
    "https://mariadb.org/",
    "https://www.cockroachlabs.com/docs/",
    # Wave 3 — Frontend, Build Tools & Mobile
    "https://webpack.js.org/",
    "https://esbuild.github.io/",
    "https://rollupjs.org/",
    "https://pnpm.io/",
    "https://bun.sh/docs",
    "https://docs.deno.com/",
    "https://storybook.js.org/",
    "https://playwright.dev/python/",
    "https://www.cypress.io/",
    "https://flutter.dev/",
    "https://reactnative.dev/",
    "https://expo.dev/",
    "https://developer.android.com/",
    "https://d3js.org/",
    "https://threejs.org/",
    "https://www.chartjs.org/",
    "https://htmx.org/",
    "https://alpinejs.dev/",
    "https://www.solidjs.com/",
    "https://qwik.dev/",
    "https://remix.run/",
    # Wave 3 — Scientific Python & AI/ML Docs
    "https://scikit-image.org/",
    "https://scipy.org/",
    "https://matplotlib.org/",
    "https://seaborn.pydata.org/",
    "https://plotly.com/python/",
    "https://jupyter.org/",
    "https://docs.pydantic.dev/",
    "https://onnx.ai/",
    "https://mlflow.org/",
    "https://www.ray.io/",
    "https://pola.rs/",
    "https://www.sympy.org/",
    "https://biopython.org/",
    "https://www.astropy.org/",
    # Wave 3 — Linux, Security, Networking & Standards
    "https://owasp.org/",
    "https://csrc.nist.gov/",
    "https://www.cve.org/",
    "https://letsencrypt.org/",
    "https://www.wireshark.org/",
    "https://nmap.org/",
    "https://curl.se/",
    "https://www.openssl.org/",
    "https://www.debian.org/",
    "https://ubuntu.com/",
    "https://fedoraproject.org/",
    "https://archlinux.org/",
    "https://www.freebsd.org/",
    "https://nixos.org/",
    "https://alpinelinux.org/",
    "https://semver.org/",
    "https://www.conventionalcommits.org/",
    "https://spdx.dev/",
    "https://creativecommons.org/",
    # Wave 3 — Global Universities, Research & Humanities
    "https://mathworld.wolfram.com/",
    "https://oeis.org/",
    "https://plato.stanford.edu/",
    "https://www.loc.gov/",
    "https://www.europeana.eu/",
    "https://www.rijksmuseum.nl/en",
    "https://www.nhm.ac.uk/",
    "https://www.kew.org/",
    "https://www.rsc.org/",
    "https://www.acm.org/",
    "https://www.mpg.de/en",
    "https://ethz.ch/en.html",
    "https://www.caltech.edu/",
    "https://www.berkeley.edu/",
    "https://www.princeton.edu/",
    "https://www.columbia.edu/",
    "https://www.uchicago.edu/",
    "https://www.cmu.edu/",
    "https://www.utoronto.ca/",
    "https://www.tudelft.nl/en/",
    "https://www.nus.edu.sg/",
    "https://www.u-tokyo.ac.jp/en/",
    "https://www.iitb.ac.in/",
    "https://www.iisc.ac.in/",
    "https://www.isro.gov.in/",
    "https://www.w3schools.com/",
    "https://www.geeksforgeeks.org/",
    "https://realpython.com/",
    "https://roadmap.sh/",
    "https://news.mit.edu/",
    # Wave 4 — Developer Tools, Cloud, CI/CD & Containers
    "https://git-scm.com/doc",
    "https://docs.github.com/en",
    "https://docs.gitlab.com/",
    "https://kubernetes.io/docs/home/",
    "https://helm.sh/docs/",
    "https://www.terraform.io/docs",
    "https://developer.hashicorp.com/",
    "https://docs.docker.com/",
    "https://podman.io/",
    "https://prometheus.io/docs/introduction/overview/",
    "https://grafana.com/docs/",
    "https://opentelemetry.io/docs/",
    "https://www.elastic.co/guide/index.html",
    "https://www.envoyproxy.io/docs/",
    "https://nginx.org/en/docs/",
    "https://httpd.apache.org/docs/",
    "https://caddyserver.com/docs/",
    "https://traefik.io/",
    "https://www.haproxy.org/",
    "https://docs.pytest.org/",
    "https://docs.astral.sh/ruff/",
    "https://docs.astral.sh/uv/",
    "https://mypy.readthedocs.io/en/stable/",
    "https://black.readthedocs.io/en/stable/",
    "https://peps.python.org/",
    "https://pypi.org/classifiers/",
    "https://docs.djangoproject.com/en/stable/",
    "https://fastapi.tiangolo.com/",
    "https://flask.palletsprojects.com/en/stable/",
    "https://docs.sqlalchemy.org/",
    "https://celeryq.dev/",
    "https://docs.celeryq.dev/en/stable/",
    "https://numpy.org/doc/stable/",
    "https://pandas.pydata.org/docs/",
    "https://scikit-learn.org/stable/",
    "https://pytorch.org/docs/stable/",
    "https://www.tensorflow.org/api_docs",
    "https://keras.io/",
    "https://huggingface.co/docs",
    "https://python.langchain.com/docs/introduction/",
    # Wave 4 — Web Standards, Specs & Reference
    "https://www.ietf.org/",
    "https://datatracker.ietf.org/",
    "https://www.rfc-editor.org/",
    "https://html.spec.whatwg.org/",
    "https://tc39.es/",
    "https://web.dev/",
    "https://caniuse.com/",
    "https://json-schema.org/",
    "https://swagger.io/specification/",
    "https://graphql.org/",
    "https://grpc.io/docs/",
    "https://protobuf.dev/",
    "https://sqlite.org/docs.html",
    "https://www.postgresql.org/docs/",
    "https://redis.io/docs/latest/",
    "https://www.mongodb.com/docs/",
    "https://dev.mysql.com/doc/",
    "https://duckdb.org/",
    "https://www.elastic.co/",
    "https://www.apache.org/",
    # Wave 4 — Science, Space, Weather, Health & Open Data
    "https://www.nasa.gov/",
    "https://science.nasa.gov/",
    "https://www.esa.int/",
    "https://www.jaxa.jp/index_e.html",
    "https://www.noaa.gov/",
    "https://www.weather.gov/",
    "https://www.ecmwf.int/",
    "https://www.cern.ch/",
    "https://www.iter.org/",
    "https://www.nsf.gov/",
    "https://www.nih.gov/",
    "https://pubmed.ncbi.nlm.nih.gov/",
    "https://www.ncbi.nlm.nih.gov/",
    "https://www.ebi.ac.uk/",
    "https://www.uniprot.org/",
    "https://www.rcsb.org/",
    "https://data.worldbank.org/",
    "https://www.un.org/en/",
    "https://data.un.org/",
    "https://ourworldindata.org/",
    # Wave 4 — Open Culture, Libraries, Reference & Education
    "https://www.gutenberg.org/",
    "https://standardebooks.org/",
    "https://www.poetryfoundation.org/",
    "https://www.bartleby.com/",
    "https://www.merriam-webster.com/",
    "https://dictionary.cambridge.org/",
    "https://www.etymonline.com/",
    "https://ocw.mit.edu/",
    "https://cs50.harvard.edu/",
    "https://online.stanford.edu/",
    "https://www.coursera.org/browse",
    "https://www.edx.org/",
    "https://www.khanacademy.org/",
    "https://brilliant.org/",
    "https://www.wolframalpha.com/",
    "https://www.desmos.com/",
    "https://www.geogebra.org/",
    "https://projecteuler.net/",
    "https://leetcode.com/",
    "https://adventofcode.com/",
]


def _normalize_url(raw: str) -> str:
    s = (raw or "").strip()
    if not s or s.startswith("#"):
        return ""
    if not s.startswith(("http://", "https://")):
        s = "https://" + s
    return s


def _load_urls(input_path: str) -> list[str]:
    if not input_path:
        return list(DEFAULT_PUBLIC_SITES)
    p = Path(input_path)
    urls: list[str] = []
    if p.suffix.lower() == ".csv":
        with p.open("r", encoding="utf-8", errors="ignore") as fh:
            for row in csv.reader(fh):
                if not row:
                    continue
                # Support Tranco format (rank,domain) or single-column URL/domain CSV
                candidate = row[1] if (len(row) >= 2 and row[0].strip().isdigit()) else row[0]
                u = _normalize_url(candidate)
                if u:
                    urls.append(u)
    else:
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            u = _normalize_url(line)
            if u:
                urls.append(u)
    return list(dict.fromkeys(urls))


def _init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_urls (
            url TEXT PRIMARY KEY,
            status TEXT DEFAULT 'pending',
            http_status INTEGER DEFAULT 0,
            challenge_kind TEXT DEFAULT '',
            title TEXT DEFAULT '',
            interactive_count INTEGER DEFAULT 0,
            links_count INTEGER DEFAULT 0,
            elapsed_ms REAL DEFAULT 0.0,
            error_code TEXT DEFAULT '',
            error TEXT DEFAULT '',
            updated_at TEXT
        )
    """)
    conn.commit()
    return conn


def _classify_error(msg: str) -> str:
    low = (msg or "").lower()
    if "timed out" in low or "timed_out" in low or "timeout" in low:
        return "TIMEOUT"
    if "err_name_not_resolved" in low:
        return "DNS_ERROR"
    if "err_connection_refused" in low or "err_connection_reset" in low or "err_connection_closed" in low:
        return "CONN_ERROR"
    if "err_cert" in low or "ssl" in low:
        return "TLS_ERROR"
    if "err_http_response_code_failure" in low or "err_aborted" in low:
        return "HTTP_ABORT"
    return "NAV_ERROR"


async def _audit_one(
    context: Any,
    sem: asyncio.Semaphore,
    url: str,
    timeout_ms: int,
    gate: SafetyGate,
) -> dict[str, Any]:
    dec = gate.check_url(url)
    if not dec.allowed:
        return {"url": url, "status": "blocked_policy", "error_code": "POLICY", "error": dec.reason, "elapsed_ms": 0.0}

    async with sem:
        t0 = time.perf_counter()
        page = await context.new_page()
        http_status = 0
        resp_headers: dict[str, str] = {}
        try:
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            http_status = int(resp.status) if resp is not None else 0
            resp_headers = {str(k).lower(): str(v) for k, v in (getattr(resp, "headers", None) or {}).items()} if resp is not None else {}

            # Check header-only WAF challenges immediately (e.g. empty-body HTTP 202 AWS WAF / 429 Vercel)
            hdr_ch = detect_text_challenge(url=page.url, response_headers=resp_headers)
            if hdr_ch.detected:
                elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
                return {
                    "url": url, "status": "challenged", "http_status": http_status,
                    "challenge_kind": hdr_ch.kind, "title": "",
                    "interactive_count": 0, "links_count": 0,
                    "elapsed_ms": elapsed, "error_code": f"CHALLENGE_{hdr_ch.kind.upper()}", "error": hdr_ch.reason,
                }

            # Brief wait for blank splash/hydration shells and meta-refresh redirects
            info = {"title": "", "inter": 0, "links": 0, "text": "", "hasPw": False}
            for attempt in range(5):
                try:
                    # Explicitly follow <meta http-equiv="refresh"> if present (e.g. sympy.org -> en/index.html)
                    meta_url = await page.evaluate("""() => {
                        const m = document.querySelector('meta[http-equiv="refresh" i]');
                        if (!m) return '';
                        const c = m.getAttribute('content') || '';
                        const match = c.match(/url\\s*=\\s*['"]?([^'";\\s]+)/i);
                        return match ? new URL(match[1], location.href).href : '';
                    }""")
                    if meta_url and meta_url != page.url:
                        await page.goto(meta_url, wait_until="domcontentloaded", timeout=timeout_ms)
                    info = await page.evaluate("""() => ({
                        title: document.title || '',
                        inter: document.querySelectorAll('a[href], button, input, select, textarea, [role="button"], [role="link"]').length,
                        links: document.querySelectorAll('a[href]').length,
                        text: document.body ? (document.body.innerText || '').slice(0, 4000) : '',
                        hasPw: !!document.querySelector('input[type="password"]'),
                    })""")
                    if info["inter"] > 0:
                        break
                    await asyncio.sleep(0.8)
                except Exception:
                    if attempt == 4:
                        raise
                    await asyncio.sleep(0.8)

            frame_urls = [str(getattr(f, "url", "") or "") for f in page.frames]
            ch = detect_text_challenge(
                url=page.url,
                title=str(info["title"]),
                text=str(info["text"]),
                frame_urls=frame_urls,
                has_password_input=bool(info["hasPw"]),
                response_headers=resp_headers,
            )
            elapsed = round((time.perf_counter() - t0) * 1000.0, 1)

            if ch.detected:
                return {
                    "url": url, "status": "challenged", "http_status": http_status,
                    "challenge_kind": ch.kind, "title": str(info["title"])[:100],
                    "interactive_count": int(info["inter"]), "links_count": int(info["links"]),
                    "elapsed_ms": elapsed, "error_code": f"CHALLENGE_{ch.kind.upper()}", "error": ch.reason,
                }
            if http_status == 429:
                return {
                    "url": url, "status": "rate_limited", "http_status": http_status,
                    "challenge_kind": "", "title": str(info["title"])[:100],
                    "interactive_count": int(info["inter"]), "links_count": int(info["links"]),
                    "elapsed_ms": elapsed, "error_code": "HTTP_429", "error": "Rate limited (HTTP 429)",
                }
            if http_status >= 400:
                return {
                    "url": url, "status": "http_error", "http_status": http_status,
                    "challenge_kind": "", "title": str(info["title"])[:100],
                    "interactive_count": int(info["inter"]), "links_count": int(info["links"]),
                    "elapsed_ms": elapsed, "error_code": f"HTTP_{http_status}", "error": f"HTTP {http_status}",
                }
            if int(info["inter"]) == 0 and not str(info["title"]).strip():
                return {
                    "url": url, "status": "blank_shell", "http_status": http_status,
                    "challenge_kind": "", "title": "",
                    "interactive_count": 0, "links_count": 0,
                    "elapsed_ms": elapsed, "error_code": "BLANK_SHELL", "error": "Zero interactive elements and empty title after retries",
                }
            return {
                "url": url, "status": "ok", "http_status": http_status,
                "challenge_kind": "", "title": str(info["title"])[:100],
                "interactive_count": int(info["inter"]), "links_count": int(info["links"]),
                "elapsed_ms": elapsed, "error_code": "", "error": "",
            }
        except Exception as exc:  # noqa: BLE001
            msg = str(exc).splitlines()[0][:200]
            return {
                "url": url, "status": "error", "http_status": http_status,
                "challenge_kind": "", "title": "",
                "interactive_count": 0, "links_count": 0,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                "error_code": _classify_error(msg), "error": msg,
            }
        finally:
            try:
                await page.close()
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)


async def _run_batch(urls: list[str], *, concurrency: int, timeout_ms: int, conn: sqlite3.Connection, allow_images: bool = False) -> list[dict[str, Any]]:
    from playwright.async_api import async_playwright

    gate = SafetyGate()
    sem = asyncio.Semaphore(max(1, concurrency))
    results: list[dict[str, Any]] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(
            accept_downloads=False,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        )
        # Skip heavy media/fonts (and images unless --allow-images) for speed and low bandwidth
        blocked_types = ("media", "font") if allow_images else ("media", "font", "image")
        await ctx.route(
            "**/*",
            lambda route: route.abort() if route.request.resource_type in blocked_types else route.continue_(),
        )
        try:
            tasks = [_audit_one(ctx, sem, u, timeout_ms, gate) for u in urls]
            for done_n, coro in enumerate(asyncio.as_completed(tasks), start=1):
                rec = await coro
                results.append(rec)
                conn.execute(
                    """UPDATE audit_urls
                       SET status=?, http_status=?, challenge_kind=?, title=?, interactive_count=?,
                           links_count=?, elapsed_ms=?, error_code=?, error=?, updated_at=?
                       WHERE url=?""",
                    (
                        rec["status"], rec.get("http_status", 0), rec.get("challenge_kind", ""),
                        rec.get("title", ""), rec.get("interactive_count", 0), rec.get("links_count", 0),
                        rec.get("elapsed_ms", 0.0), rec.get("error_code", ""), rec.get("error", ""),
                        datetime.now(UTC).isoformat(), rec["url"],
                    ),
                )
                if done_n % 10 == 0 or done_n == len(urls):
                    conn.commit()
                print(
                    f"[{done_n:>4}/{len(urls)}] [{rec['status'].upper():<11}] {rec['elapsed_ms']:>6.0f}ms "
                    f"el={rec.get('interactive_count',0):<4} {rec['url'][:55]} {rec.get('error_code','')}",
                    flush=True,
                )
            conn.commit()
        finally:
            await ctx.close()
            await browser.close()
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Resumable async mass website auditor (50 to 10,000+ URLs)")
    parser.add_argument("--input", default="", help="Optional TXT/CSV file of URLs/domains (supports Tranco rank,domain CSV)")
    parser.add_argument("--db", default="data/mass_web_audit.db", help="Resumable SQLite WAL checkpoint DB")
    parser.add_argument("--report", default="data/canary_mass_audit_report.json", help="JSON summary report output")
    parser.add_argument("--limit", type=int, default=0, help="Max pending URLs to audit in this batch (0=all)")
    parser.add_argument("--concurrency", type=int, default=5, help="Parallel async tabs (default: 5)")
    parser.add_argument("--timeout-ms", type=int, default=15000, help="Per-URL timeout in ms (default: 15000)")
    parser.add_argument("--retry-errors", action="store_true", help="Reset prior error/blank_shell rows back to pending")
    parser.add_argument("--allow-images", action="store_true", help="Allow image requests (helps sites sensitive to blocked images)")
    args = parser.parse_args()

    conn = _init_db(Path(args.db))
    try:
        urls = _load_urls(args.input)
        conn.executemany("INSERT OR IGNORE INTO audit_urls (url, status) VALUES (?, 'pending')", [(u,) for u in urls])
        if args.retry_errors:
            conn.execute("UPDATE audit_urls SET status='pending' WHERE status IN ('error', 'blank_shell')")
        conn.commit()

        q = "SELECT url FROM audit_urls WHERE status='pending'"
        params: tuple[Any, ...] = ()
        if args.limit and args.limit > 0:
            q += " LIMIT ?"
            params = (int(args.limit),)
        pending = [r["url"] for r in conn.execute(q, params).fetchall()]

        if not pending:
            print("All URLs in DB are already audited. Pass --retry-errors to re-check failures.")
        else:
            print(f"Auditing {len(pending)} URL(s) (concurrency={args.concurrency}, timeout={args.timeout_ms}ms)...", flush=True)
            asyncio.run(_run_batch(pending, concurrency=args.concurrency, timeout_ms=args.timeout_ms, conn=conn, allow_images=bool(args.allow_images)))

        # Build overall DB summary + grouped bug clusters
        all_rows = [dict(r) for r in conn.execute("SELECT * FROM audit_urls").fetchall()]
        status_counts = dict(Counter(r["status"] for r in all_rows))
        err_clusters = dict(Counter(r["error_code"] for r in all_rows if r["error_code"]))
        ok_n = status_counts.get("ok", 0)
        ch_n = status_counts.get("challenged", 0)
        tot = len(all_rows)
        summary = {
            "total_in_db": tot,
            "audited": tot - status_counts.get("pending", 0),
            "status_counts": status_counts,
            "error_clusters": err_clusters,
            "open_ok_rate": round(ok_n / max(1, tot - status_counts.get("pending", 0)), 4),
            "handled_cleanly_rate": round((ok_n + ch_n) / max(1, tot - status_counts.get("pending", 0)), 4),
        }
        report = {
            "timestamp": datetime.now(UTC).isoformat(),
            "summary": summary,
            "failures": [
                {"url": r["url"], "status": r["status"], "error_code": r["error_code"], "error": r["error"]}
                for r in all_rows if r["status"] in ("error", "http_error", "blank_shell")
            ][:100],
            "challenged": [
                {"url": r["url"], "kind": r["challenge_kind"], "title": r["title"]}
                for r in all_rows if r["status"] == "challenged"
            ][:100],
        }
        rep_path = Path(args.report)
        rep_path.parent.mkdir(parents=True, exist_ok=True)
        rep_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("\n=== MASS AUDIT SUMMARY ===")
        print(json.dumps(summary, indent=2))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
