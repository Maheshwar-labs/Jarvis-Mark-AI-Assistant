"""
plugins/_brahmand_research.py — Live Multi-Source Scholarly Engine & Capped JSON KB.

WHAT IT IS
    Connects JARVIS Brahmand 3D to live public scientific indexes using Python's
    standard library only (zero extra pip packages) and stores cached hits
    strictly in memory/nexus_brahmand_kb.json via _nexus_core.save_json so
    NEXUS privacy export/delete and size caps cover everything cleanly:
      • arXiv API        — Real-time access to millions of physics/math/CS papers.
      • Crossref API     — Real-time access to millions of peer-reviewed articles.
      • OpenLibrary API  — Real-time access to millions of science books.
      • Wikipedia REST   — Concise verified encyclopedic summaries.
      • Repo web_search  — Optional fallback via player.run_tool when exposed.

    Hardening included:
      • Per-host Circuit Breaker (auto-skips a failing/offline host for 60s so
        offline queries never stall).
      • In-memory TTL query cache to prevent redundant API hits.
      • Kill-switch checks via _nexus_core.GOVERNOR.is_cancelled().

HOW TO USE IT
    Called from worker threads in plugins/brahmand_vfx.py via gather_knowledge().

WHAT IT DOES NOT DO
    • Never creates un-capped SQLite/temp files outside memory/nexus_*.json.
    • Never touches config/api_keys.json or calls Gemini directly.

WHAT TO KNOW BEFORE TRUSTING IT
    Network timeouts are capped at 3.2 seconds per source and always fall back
    cleanly to the local 25-scientist / 100-book / 1,050-experiment vault.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import re
import threading
import time
from typing import Any, Callable
from urllib.parse import quote_plus
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from plugins import _brahmand_vault as vault

_HTTP_TIMEOUT = 3.2
_CIRCUIT_COOLDOWN_S = 60.0
_MEM_CACHE_TTL_S = 300.0
_MAX_JSON_RECORDS = 180
_USER_AGENT = "JARVIS-Brahmand-Research/3.0 (Educational Local Assistant)"


# ── Per-Host Circuit Breaker & In-Memory Query Cache ─────────────────────────

class HostCircuitBreaker:
    """Prevents repeated 3-second timeouts when offline or rate-limited."""

    def __init__(self, cooldown_s: float = _CIRCUIT_COOLDOWN_S, clock: Callable[[], float] = time.monotonic) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._cooldown = float(cooldown_s)
        self._tripped_until: dict[str, float] = {}

    def allow(self, host: str) -> bool:
        now = self._clock()
        with self._lock:
            return now >= self._tripped_until.get(host, 0.0)

    def trip(self, host: str) -> None:
        with self._lock:
            self._tripped_until[host] = self._clock() + self._cooldown

    def reset(self, host: str) -> None:
        with self._lock:
            self._tripped_until.pop(host, None)


BREAKER = HostCircuitBreaker()
_QUERY_CACHE_LOCK = threading.Lock()
_QUERY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _is_cancelled() -> bool:
    try:
        from plugins import _nexus_core as core
        return bool(core.GOVERNOR.is_cancelled())
    except Exception:
        return False


# ── Capped JSON Knowledge Cache (memory/nexus_brahmand_kb.json) ──────────────

class JsonKnowledgeCache:
    """Bounded local JSON index integrated with NEXUS export/delete & byte caps."""

    STEM = "brahmand_kb"

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        try:
            from plugins import _nexus_core as core
            data = core.load_json(self.STEM, {"entries": []})
            if isinstance(data, dict) and isinstance(data.get("entries"), list):
                return data
        except Exception:
            pass
        return {"entries": []}

    def _save(self, data: dict[str, Any]) -> None:
        try:
            from plugins import _nexus_core as core
            core.save_json(self.STEM, data)
        except Exception:
            pass

    def upsert_many(self, items: list[dict[str, str]]) -> int:
        if not items:
            return 0
        with self._lock:
            store = self._load()
            entries: list[dict[str, str]] = list(store.get("entries") or [])
            by_key = {(e.get("kind", ""), e.get("title", "").lower()): i for i, e in enumerate(entries)}
            added = 0
            for it in items:
                kind = str(it.get("kind") or "article")[:16]
                title = str(it.get("title") or "").strip()[:160]
                summary = str(it.get("summary") or "").strip()[:320]
                if not title or not summary:
                    continue
                rec = {
                    "kind": kind,
                    "title": title,
                    "author": str(it.get("author") or "").strip()[:80],
                    "year": str(it.get("year") or "").strip()[:8],
                    "summary": summary,
                }
                k = (kind, title.lower())
                if k in by_key:
                    entries[by_key[k]] = rec
                else:
                    entries.append(rec)
                    by_key[k] = len(entries) - 1
                    added += 1
            if len(entries) > _MAX_JSON_RECORDS:
                entries = entries[-_MAX_JSON_RECORDS:]
            store["entries"] = entries
            self._save(store)
            return added

    def search(self, query: str, limit: int = 5) -> list[dict[str, str]]:
        q_toks = {t for t in re.findall(r"[a-z0-9]+", (query or "").lower()) if len(t) >= 3}
        if not q_toks:
            return []
        with self._lock:
            entries = list(self._load().get("entries") or [])
        scored: list[tuple[int, dict[str, str]]] = []
        for e in entries:
            hay = f"{e.get('title', '')} {e.get('author', '')} {e.get('summary', '')}".lower()
            hits = sum(1 for t in q_toks if t in hay)
            if hits > 0:
                scored.append((hits, e))
        scored.sort(key=lambda x: -x[0])
        return [e for _, e in scored[:limit]]

    def count(self) -> int:
        with self._lock:
            return len(self._load().get("entries") or [])


KB_CACHE = JsonKnowledgeCache()


# ── Live Public Scholarly API Fetchers (Standard Library Only) ───────────────

def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _http_get(host_tag: str, url: str) -> bytes:
    if _is_cancelled() or not BREAKER.allow(host_tag):
        return b""
    try:
        req = Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "*/*"})
        with urlopen(req, timeout=_HTTP_TIMEOUT) as resp:
            data = resp.read(140_000)
        BREAKER.reset(host_tag)
        return data
    except Exception:
        BREAKER.trip(host_tag)
        return b""


def fetch_arxiv_papers(query: str, max_results: int = 4) -> list[dict[str, str]]:
    q = quote_plus(query.strip()[:120])
    url = f"https://export.arxiv.org/api/query?search_query=all:{q}&start=0&max_results={int(max_results)}"
    raw = _http_get("arxiv", url)
    if not raw:
        return []
    try:
        root = ET.fromstring(raw)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        out: list[dict[str, str]] = []
        for entry in root.findall("a:entry", ns):
            title = _clean(entry.findtext("a:title", default="", namespaces=ns))
            summary = _clean(entry.findtext("a:summary", default="", namespaces=ns))[:280]
            year = _clean(entry.findtext("a:published", default="", namespaces=ns))[:4]
            authors = [_clean(a.findtext("a:name", default="", namespaces=ns)) for a in entry.findall("a:author", ns)[:2]]
            if title and summary:
                out.append({"kind": "arxiv", "title": title[:150], "author": ", ".join(authors),
                            "year": year, "summary": summary})
        return out
    except Exception:
        return []


def fetch_crossref_articles(query: str, max_results: int = 3) -> list[dict[str, str]]:
    """Fetch peer-reviewed scholarly articles from Crossref's open REST API."""
    q = quote_plus(query.strip()[:120])
    url = f"https://api.crossref.org/works?query={q}&rows={int(max_results)}&select=title,author,published,container-title"
    raw = _http_get("crossref", url)
    if not raw:
        return []
    try:
        data = json.loads(raw.decode("utf-8", "ignore"))
        out: list[dict[str, str]] = []
        for item in ((data.get("message") or {}).get("items") or [])[:max_results]:
            titles = item.get("title") or []
            title = _clean(titles[0] if titles else "")
            if not title:
                continue
            authors = item.get("author") or []
            a_name = _clean(f"{authors[0].get('given', '')} {authors[0].get('family', '')}") if authors else "Peer-reviewed"
            parts = ((item.get("published") or {}).get("date-parts") or [[""]])[0]
            year = str(parts[0]) if parts else ""
            journal = _clean((item.get("container-title") or ["Journal"])[0])
            out.append({"kind": "journal", "title": title[:150], "author": a_name[:70], "year": year[:4],
                        "summary": f"Published in {journal} ({year or 'n/a'}) by {a_name}."})
        return out
    except Exception:
        return []


def fetch_openlibrary_books(query: str, max_results: int = 3) -> list[dict[str, str]]:
    q = quote_plus(query.strip()[:100])
    url = f"https://openlibrary.org/search.json?q={q}&limit={int(max_results)}&fields=title,author_name,first_publish_year,subject"
    raw = _http_get("openlibrary", url)
    if not raw:
        return []
    try:
        data = json.loads(raw.decode("utf-8", "ignore"))
        out: list[dict[str, str]] = []
        for doc in (data.get("docs") or [])[:max_results]:
            title = _clean(doc.get("title", ""))
            if not title:
                continue
            authors = doc.get("author_name") or []
            author = _clean(authors[0] if authors else "Unknown")
            year = str(doc.get("first_publish_year") or "")
            subj = ", ".join(str(s) for s in (doc.get("subject") or [])[:3])
            out.append({"kind": "book", "title": title[:140], "author": author[:70], "year": year[:4],
                        "summary": f"Book by {author} ({year or 'n/a'}). Topics: {subj or 'Science'}."})
        return out
    except Exception:
        return []


def fetch_wikipedia_brief(query: str) -> list[dict[str, str]]:
    q = quote_plus(query.strip()[:100])
    raw = _http_get("wikipedia", f"https://en.wikipedia.org/w/api.php?action=opensearch&search={q}&limit=1&format=json")
    if not raw:
        return []
    try:
        hits = json.loads(raw.decode("utf-8", "ignore"))
        titles = hits[1] if isinstance(hits, list) and len(hits) > 1 else []
        if not titles:
            return []
        slug = quote_plus(str(titles[0]).replace(" ", "_"))
        raw2 = _http_get("wikipedia", f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}")
        if not raw2:
            return []
        js = json.loads(raw2.decode("utf-8", "ignore"))
        extract = _clean(js.get("extract", ""))[:360]
        if not extract:
            return []
        return [{"kind": "wiki", "title": str(js.get("title") or titles[0])[:140], "author": "Wikipedia",
                 "year": "", "summary": extract}]
    except Exception:
        return []


def _try_repo_web_search(query: str, player) -> str:
    if _is_cancelled() or player is None or not callable(getattr(player, "run_tool", None)):
        return ""
    for tool_name in ("web_search", "search_web", "google_search"):
        try:
            res = str(player.run_tool(tool_name, {"query": query}) or "").strip()
            if res and not res.lower().startswith(("unknown", "error", "failed")):
                return res[:700]
        except Exception:
            continue
    return ""


# ── Unified Parallel Knowledge Aggregator ────────────────────────────────────

def gather_knowledge(query: str, player=None, allow_live: bool = True, deep_batch: bool = False) -> dict[str, Any]:
    """Combine local 25-scientist / 100-book / 1,050-experiment vault with live
    arXiv, Crossref, OpenLibrary, Wikipedia, and capped JSON cache."""
    q_norm = re.sub(r"\s+", " ", (query or "").strip().lower())
    cache_k = f"{int(allow_live)}|{int(deep_batch)}|{q_norm}"
    now = time.monotonic()

    with _QUERY_CACHE_LOCK:
        hit = _QUERY_CACHE.get(cache_k)
        if hit and now < hit[0]:
            return dict(hit[1])

    local = vault.search_vault(query, top_k=3)
    cached_hits = KB_CACHE.search(query, limit=4)

    live_arxiv: list[dict[str, str]] = []
    live_crossref: list[dict[str, str]] = []
    live_books: list[dict[str, str]] = []
    live_wiki: list[dict[str, str]] = []
    web_snippet = ""

    if allow_live and not _is_cancelled():
        n_art = 6 if deep_batch else 3
        n_bk = 4 if deep_batch else 2
        with ThreadPoolExecutor(max_workers=5, thread_name_prefix="brahmand-kb") as pool:
            f_ax = pool.submit(fetch_arxiv_papers, query, n_art)
            f_cr = pool.submit(fetch_crossref_articles, query, n_art)
            f_bk = pool.submit(fetch_openlibrary_books, query, n_bk)
            f_wk = pool.submit(fetch_wikipedia_brief, query)
            f_wb = pool.submit(_try_repo_web_search, query, player)
            for fut, tag in ((f_ax, "ax"), (f_cr, "cr"), (f_bk, "bk"), (f_wk, "wk"), (f_wb, "wb")):
                if _is_cancelled():
                    break
                try:
                    val = fut.result(timeout=3.8)
                    if tag == "ax":
                        live_arxiv = val
                    elif tag == "cr":
                        live_crossref = val
                    elif tag == "bk":
                        live_books = val
                    elif tag == "wk":
                        live_wiki = val
                    else:
                        web_snippet = val
                except Exception:
                    pass

        merged_new = live_arxiv + live_crossref + live_books + live_wiki
        if merged_new and not _is_cancelled():
            KB_CACHE.upsert_many(merged_new)

    articles_all = live_arxiv + live_crossref
    books_all = live_books or [{"title": b["title"], "author": b["author"], "year": ""} for b in local["books"][:3]]

    parts: list[str] = []
    citations: list[str] = []

    if local["scientists"]:
        lines = [f"- {s['name']} ({s['era']}): {s['breakthrough']} [Eq: {', '.join(s['equations'][:2])}]"
                 for s in local["scientists"][:2]]
        parts.append("MATCHED SCIENTISTS:\n" + "\n".join(lines))
        citations.append(f"SCI: {local['scientists'][0]['name']}")

    lab = local["lab_run"]
    parts.append(f"COMPUTED PHYSICS LAB RUN:\n- [{lab['id']}] {lab['domain']}: {lab['input']} -> {lab['result']}")
    citations.append(f"LAB: {lab['id']}")

    if local["experiments"]:
        lines = [f"- {e['name']}: {e['result']}" for e in local["experiments"][:2]]
        parts.append("LANDMARK EXPERIMENTS:\n" + "\n".join(lines))

    if books_all:
        lines = [f"- {b['title']} ({b['author']})" for b in books_all[:3]]
        parts.append("REFERENCE BOOKS:\n" + "\n".join(lines))
        citations.append(f"BOOK: {books_all[0]['title'][:19]}")

    if articles_all:
        lines = [f"- [{a['kind'].upper()}] {a['title']} ({a['year']}): {a['summary'][:160]}" for a in articles_all[:3]]
        parts.append("LIVE SCHOLARLY ARTICLES:\n" + "\n".join(lines))
        citations.append(f"PAPER: {articles_all[0]['title'][:18]}")
    elif cached_hits:
        lines = [f"- [{c['kind']}] {c['title']}: {c['summary'][:150]}" for c in cached_hits[:2]]
        parts.append("CACHED RESEARCH KB:\n" + "\n".join(lines))

    if live_wiki:
        parts.append(f"WIKIPEDIA:\n- {live_wiki[0]['title']}: {live_wiki[0]['summary']}")
    if web_snippet:
        parts.append(f"WEB CONTEXT:\n{web_snippet}")

    pack = {
        "local": local,
        "live_articles": articles_all,
        "live_books": live_books,
        "live_wiki": live_wiki,
        "web_snippet": web_snippet,
        "kb_cached_total": KB_CACHE.count(),
        "citations": citations[:4],
        "context_block": "\n\n".join(parts)[:3400],
    }

    with _QUERY_CACHE_LOCK:
        if len(_QUERY_CACHE) > 24:
            _QUERY_CACHE.clear()
        _QUERY_CACHE[cache_k] = (now + _MEM_CACHE_TTL_S, pack)
    return pack