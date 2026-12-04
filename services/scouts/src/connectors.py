"""Source connectors for M4 Scouts (Hacker News, GitHub, Reddit).

Each connector fetches exclusively through M5FetchClient and normalizes items
into schemas.idea_card.IdeaCard instances.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import quote_plus

import structlog

from schemas.idea_card import IdeaCard
from services.scouts.src.client import M5FetchClient, make_card_id

logger = structlog.get_logger("m4-connectors")

_NICHE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "devtools": ("cli", "sdk", "ci", "devops", "docker", "kubernetes", "git", "api", "debug", "test", "ide"),
    "ai-agents": ("llm", "agent", "rag", "fine-tune", "prompt", "copilot", "eval", "embedding", "model"),
    "edtech": ("student", "course", "university", "study", "homework", "exam", "flashcard", "tutor", "campus"),
    "fintech": ("invoice", "billing", "tax", "accounting", "expense", "payroll", "payment", "budget"),
    "healthtech": ("clinic", "patient", "mental health", "fitness", "sleep", "medical", "therapy"),
    "productivity": ("calendar", "notes", "task", "workflow", "automation", "meeting", "email", "markdown"),
    "ecommerce": ("shopify", "store", "checkout", "inventory", "seller", "marketplace", "cart"),
    "security": ("auth", "rbac", "vulnerability", "scan", "compliance", "privacy", "secret", "audit"),
}


def infer_niche_tags(text: str, extra_tags: list[str] | None = None) -> list[str]:
    """Assign deterministic niche tags from text keywords and source tags."""
    lower = text.lower()
    tags: list[str] = []
    for niche, kws in _NICHE_KEYWORDS.items():
        if any(kw in lower for kw in kws):
            tags.append(niche)
    for t in extra_tags or []:
        clean = re.sub(r"[^a-z0-9\-]+", "-", t.lower()).strip("-")
        if clean and clean not in tags:
            tags.append(clean)
    return tags[:5] if tags else ["general-saas"]


def _epoch_to_date(ts: float | None) -> date | None:
    if not ts:
        return None
    try:
        return datetime.fromtimestamp(float(ts), tz=UTC).date()
    except (ValueError, OSError, OverflowError):
        return None


def _iso_to_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return datetime.fromisoformat(val).date()
    except ValueError:
        return None


async def scout_hackernews(
    fetcher: M5FetchClient,
    query: str | None = None,
    limit: int = 30,
) -> tuple[list[IdeaCard], list[str]]:
    """Collect startup/product/pain discussions from Hacker News via M5."""
    cards: list[IdeaCard] = []
    errors: list[str] = []
    today = datetime.now(UTC).date()

    if query:
        search_url = (
            f"https://hn.algolia.com/api/v1/search_by_date"
            f"?query={quote_plus(query)}&tags=(story,show_hn,ask_hn)&hitsPerPage={min(limit, 50)}"
        )
        try:
            res = await fetcher.fetch(search_url, source="hackernews", purpose="scout_hn_search")
            data = json.loads(res.get("text") or res.get("html") or "{}")
            for hit in (data.get("hits") or [])[:limit]:
                title = (hit.get("title") or "").strip()
                if not title:
                    continue
                oid = str(hit.get("objectID") or "")
                url = hit.get("url") or f"https://news.ycombinator.com/item?id={oid}"
                story_text = (hit.get("story_text") or title).strip()
                tags = infer_niche_tags(f"{title} {story_text}")
                cards.append(
                    IdeaCard(
                        id=make_card_id("hackernews", url or oid),
                        name=title[:120],
                        summary=title[:240],
                        problem=story_text[:500] or title,
                        customer="developers and technical founders",
                        niche_tags=tags,
                        stage="launched" if title.lower().startswith("show hn") else "unknown",
                        source="hackernews",
                        url=url,
                        published_at=_iso_to_date(hit.get("created_at")),
                        fetched_at=today,
                        text=f"{title}. {story_text}".strip(),
                    )
                )
        except (RuntimeError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"hn_search_error: {exc}")
        return cards, errors

    # Default: Firebase Show HN + Ask HN + Best HN stories
    story_ids: list[int] = []
    endpoints = (
        ("showstories.json", "askstories.json", "beststories.json", "topstories.json")
        if limit > 80
        else ("showstories.json", "askstories.json")
    )
    for endpoint in endpoints:
        try:
            res = await fetcher.fetch(
                f"https://hacker-news.firebaseio.com/v0/{endpoint}",
                source="hackernews",
                purpose="scout_hn_ids",
            )
            ids = json.loads(res.get("text") or res.get("html") or "[]")
            if isinstance(ids, list):
                story_ids.extend(int(i) for i in ids[: max(1, limit // len(endpoints) + 25)])
        except (RuntimeError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"hn_list_{endpoint}: {exc}")

    seen_ids: set[int] = set()
    for item_id in story_ids:
        if len(cards) >= limit:
            break
        if item_id in seen_ids:
            continue
        seen_ids.add(item_id)
        try:
            res = await fetcher.fetch(
                f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json",
                source="hackernews",
                purpose="scout_hn_item",
            )
            item = json.loads(res.get("text") or res.get("html") or "{}")
            title = (item.get("title") or "").strip()
            if not title:
                continue
            body = (item.get("text") or title).strip()
            url = item.get("url") or f"https://news.ycombinator.com/item?id={item_id}"
            cards.append(
                IdeaCard(
                    id=make_card_id("hackernews", str(item_id)),
                    name=title[:120],
                    summary=title[:240],
                    problem=body[:500],
                    customer="developers and early adopters",
                    niche_tags=infer_niche_tags(f"{title} {body}"),
                    stage="launched" if title.lower().startswith("show hn") else "unknown",
                    source="hackernews",
                    url=url,
                    published_at=_epoch_to_date(item.get("time")),
                    fetched_at=today,
                    text=f"{title}. {body}".strip(),
                )
            )
        except (RuntimeError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"hn_item_{item_id}: {exc}")
    return cards, errors


async def scout_github(
    fetcher: M5FetchClient,
    query: str | None = None,
    limit: int = 30,
) -> tuple[list[IdeaCard], list[str]]:
    """Collect open-source projects and developer pain niches from GitHub REST API via M5."""
    cards: list[IdeaCard] = []
    errors: list[str] = []
    today = datetime.now(UTC).date()
    q = query or "stars:>50 pushed:>2025-01-01"
    per_page = min(max(limit, 1), 100)
    url = f"https://api.github.com/search/repositories?q={quote_plus(q)}&sort=stars&order=desc&per_page={per_page}"
    try:
        res = await fetcher.fetch(url, source="github", purpose="scout_github_search")
        data = json.loads(res.get("text") or res.get("html") or "{}")
        for repo in (data.get("items") or [])[:limit]:
            full_name = (repo.get("full_name") or repo.get("name") or "").strip()
            html_url = (repo.get("html_url") or "").strip()
            if not full_name or not html_url:
                continue
            desc = (repo.get("description") or f"Open-source project {full_name}").strip()
            topics = [str(t) for t in (repo.get("topics") or [])]
            stars = int(repo.get("stargazers_count") or 0)
            lang = repo.get("language") or "software"
            text = f"{full_name}: {desc}. Language: {lang}. Stars: {stars}. Topics: {', '.join(topics)}"
            cards.append(
                IdeaCard(
                    id=make_card_id("github", html_url),
                    name=full_name[:120],
                    summary=desc[:240],
                    problem=desc[:500],
                    customer=f"{lang} developers and engineering teams",
                    niche_tags=infer_niche_tags(text, topics),
                    stage="launched",
                    source="github",
                    url=html_url,
                    published_at=_iso_to_date(repo.get("created_at")),
                    fetched_at=today,
                    text=text,
                )
            )
    except (RuntimeError, ValueError, KeyError, TypeError) as exc:
        errors.append(f"github_search_error: {exc}")
    return cards, errors


async def scout_reddit(
    fetcher: M5FetchClient,
    query: str | None = None,
    limit: int = 30,
) -> tuple[list[IdeaCard], list[str]]:
    """Collect user pain points and side-project launches from Reddit JSON API via M5."""
    cards: list[IdeaCard] = []
    errors: list[str] = []
    today = datetime.now(UTC).date()

    subreddits = ["SideProject", "startups", "SaaS"]
    per_sub = max(5, limit // len(subreddits) + 2)
    for sub in subreddits:
        if len(cards) >= limit:
            break
        if query:
            url = f"https://www.reddit.com/r/{sub}/search.json?q={quote_plus(query)}&restrict_sr=1&sort=top&t=year&limit={per_sub}"
        else:
            url = f"https://www.reddit.com/r/{sub}/top.json?t=month&limit={per_sub}"
        try:
            res = await fetcher.fetch(url, source="reddit", purpose=f"scout_reddit_{sub}")
            data: dict[str, Any] = json.loads(res.get("text") or res.get("html") or "{}")
            children = (data.get("data") or {}).get("children") or []
            for child in children:
                if len(cards) >= limit:
                    break
                post = child.get("data") or {}
                title = (post.get("title") or "").strip()
                permalink = (post.get("permalink") or "").strip()
                if not title or not permalink:
                    continue
                post_url = f"https://www.reddit.com{permalink}"
                selftext = (post.get("selftext") or title).strip()
                cards.append(
                    IdeaCard(
                        id=make_card_id("reddit", post_url),
                        name=title[:120],
                        summary=title[:240],
                        problem=selftext[:500] or title,
                        customer=f"r/{sub} community builders and users",
                        niche_tags=infer_niche_tags(f"{title} {selftext}", [sub]),
                        stage="unknown",
                        source="reddit",
                        url=post_url,
                        published_at=_epoch_to_date(post.get("created_utc")),
                        fetched_at=today,
                        text=f"{title}. {selftext}".strip(),
                    )
                )
        except (RuntimeError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"reddit_{sub}_error: {exc}")
    return cards, errors


async def scout_devto(
    fetcher: M5FetchClient,
    query: str | None = None,
    limit: int = 30,
) -> tuple[list[IdeaCard], list[str]]:
    """Collect developer launches, pain points, and niche articles from Dev.to REST API via M5."""
    cards: list[IdeaCard] = []
    errors: list[str] = []
    today = datetime.now(UTC).date()
    tag = (query or "devtools").strip().lower().replace(" ", "")
    per_page = min(max(limit, 1), 100)
    url = f"https://dev.to/api/articles?tag={quote_plus(tag)}&per_page={per_page}"
    try:
        res = await fetcher.fetch(url, source="devto", purpose="scout_devto")
        articles = json.loads(res.get("text") or res.get("html") or "[]")
        for art in articles[:limit]:
            title = (art.get("title") or "").strip()
            art_url = (art.get("url") or "").strip()
            if not title or not art_url:
                continue
            desc = (art.get("description") or title).strip()
            tag_list = [str(t) for t in (art.get("tag_list") or [])]
            cards.append(
                IdeaCard(
                    id=make_card_id("devto", art_url),
                    name=title[:120],
                    summary=desc[:240],
                    problem=desc[:500],
                    customer="software developers and builders",
                    niche_tags=infer_niche_tags(f"{title} {desc}", tag_list),
                    stage="launched" if "showdev" in tag_list else "unknown",
                    source="devto",
                    url=art_url,
                    published_at=_iso_to_date(art.get("published_at")),
                    fetched_at=today,
                    text=f"{title}. {desc}. Tags: {', '.join(tag_list)}".strip(),
                )
            )
    except (RuntimeError, ValueError, KeyError, TypeError) as exc:
        errors.append(f"devto_{tag}_error: {exc}")
    return cards, errors


async def scout_stackexchange(
    fetcher: M5FetchClient,
    query: str | None = None,
    limit: int = 30,
) -> tuple[list[IdeaCard], list[str]]:
    """Collect real recurring developer/tool pain points from Stack Exchange API via M5."""
    cards: list[IdeaCard] = []
    errors: list[str] = []
    today = datetime.now(UTC).date()
    tagged = quote_plus(query or "python")
    pagesize = min(max(limit, 1), 100)
    url = (
        f"https://api.stackexchange.com/2.3/questions"
        f"?order=desc&sort=votes&tagged={tagged}&site=stackoverflow&pagesize={pagesize}"
    )
    try:
        res = await fetcher.fetch(url, source="stackexchange", purpose="scout_se")
        data = json.loads(res.get("text") or res.get("html") or "{}")
        for q in (data.get("items") or [])[:limit]:
            title = (q.get("title") or "").strip()
            link = (q.get("link") or "").strip()
            if not title or not link:
                continue
            tags = [str(t) for t in (q.get("tags") or [])]
            score = int(q.get("score") or 0)
            cards.append(
                IdeaCard(
                    id=make_card_id("stackexchange", link),
                    name=title[:120],
                    summary=title[:240],
                    problem=f"Developer pain ({score} votes): {title}",
                    customer="software engineers",
                    niche_tags=infer_niche_tags(f"{title} {' '.join(tags)}", tags),
                    stage="unknown",
                    source="stackexchange",
                    url=link,
                    published_at=_epoch_to_date(q.get("creation_date")),
                    fetched_at=today,
                    text=f"{title}. Tags: {', '.join(tags)}. Votes: {score}",
                )
            )
    except (RuntimeError, ValueError, KeyError, TypeError) as exc:
        errors.append(f"stackexchange_error: {exc}")
    return cards, errors


CONNECTORS = {
    "hackernews": scout_hackernews,
    "hn": scout_hackernews,
    "github": scout_github,
    "reddit": scout_reddit,
    "devto": scout_devto,
    "stackexchange": scout_stackexchange,
}
