"""
Academic Literature Search & Literature Cache Service.

Implements:
1. arXiv API Wrapper: Queries arXiv using the `arxiv` python library or direct XML REST calls to
   http://export.arxiv.org/api/query. Extracts title, authors, published year, abstract, URL, DOI, and BibTeX.
2. Semantic Scholar API Wrapper: Queries https://api.semanticscholar.org/graph/v1/paper/search using `requests`.
   Extracts title, authors, abstract, year, URL, DOI, and citationStyles (specifically BibTeX).
3. Literature Cache Integration: Stores and deduplicates fetched papers into the `literature_cache`
   table in SQLite (workbench.db) to ensure the agent only cites validated papers in the final report generation.
"""

import asyncio
import json
import logging
import os
import re
import sqlite3
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from app.core.config import DB_PATH, SEMANTIC_SCHOLAR_API_KEY

logger = logging.getLogger(__name__)

# User-Agent header for respectful academic API calls
DEFAULT_USER_AGENT = "AcademicWorkbench/1.0 (academic-research-copilot; mailto:academic-workbench@local)"


# ─── BibTeX Citation Builder Helper ──────────────────────────────────────────

def generate_bibtex_entry(
    title: str,
    authors: List[str],
    year: Optional[int],
    url: Optional[str] = None,
    doi: Optional[str] = None,
    source: str = "arxiv",
    journal: Optional[str] = None,
    entry_id: Optional[str] = None,
) -> str:
    """
    Constructs a standardized, valid BibTeX citation string.
    Ensures that every discovered paper has a usable citation for LaTeX / IEEE compilation.
    """
    first_author = "unknown"
    if authors:
        # Extract last name of the primary author
        name_parts = authors[0].strip().split()
        first_author = name_parts[-1].lower() if name_parts else "author"
        first_author = re.sub(r"[^a-z0-9]", "", first_author) or "author"

    yr_str = str(year) if year else "nodate"
    first_word = re.sub(r"[^a-z0-9]", "", (title.split()[0] if title else "paper").lower())
    cite_key = f"{first_author}{yr_str}{first_word}"

    author_str = " and ".join(authors) if authors else "Unknown"
    clean_title = re.sub(r"\s+", " ", title).strip()

    lines = [
        f"@article{{{cite_key},",
        f"  title = {{{{{clean_title}}}}},",
        f"  author = {{{author_str}}},",
    ]
    if year:
        lines.append(f"  year = {{{year}}},")
    if doi:
        lines.append(f"  doi = {{{doi}}},")
    if url:
        lines.append(f"  url = {{{url}}},")
    if journal:
        lines.append(f"  journal = {{{journal}}},")
    elif source == "arxiv":
        lines.append("  journal = {arXiv preprint},")
        if entry_id and "arxiv.org/abs/" in entry_id:
            arxiv_num = entry_id.split("arxiv.org/abs/")[-1].strip()
            lines.append(f"  eprint = {{{arxiv_num}}},")
            lines.append("  archivePrefix = {arXiv},")
    lines.append("}")
    return "\n".join(lines)


# ─── 1. arXiv API Wrapper ────────────────────────────────────────────────────

def _search_arxiv_rest(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """
    Direct Atom XML REST search against http://export.arxiv.org/api/query.
    Provides a zero-dependency, resilient fallback if the arxiv python library fails.
    """
    endpoint = "http://export.arxiv.org/api/query"
    params = {
        "search_query": f"all:{query}",
        "start": 0,
        "max_results": max_results,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }
    headers = {"User-Agent": DEFAULT_USER_AGENT}

    resp = requests.get(endpoint, params=params, headers=headers, timeout=15)
    resp.raise_for_status()

    root = ET.fromstring(resp.content)
    atom_ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "arxiv": "http://arxiv.org/schemas/atom",
    }

    papers: List[Dict[str, Any]] = []

    for entry in root.findall("atom:entry", atom_ns):
        title_el = entry.find("atom:title", atom_ns)
        title = re.sub(r"\s+", " ", title_el.text).strip() if (title_el is not None and title_el.text) else ""
        if not title:
            continue

        summary_el = entry.find("atom:summary", atom_ns)
        abstract = re.sub(r"\s+", " ", summary_el.text).strip() if (summary_el is not None and summary_el.text) else ""

        pub_el = entry.find("atom:published", atom_ns)
        year: Optional[int] = None
        if pub_el is not None and pub_el.text:
            match = re.search(r"(\d{4})", pub_el.text)
            if match:
                year = int(match.group(1))

        authors: List[str] = []
        for author_el in entry.findall("atom:author", atom_ns):
            name_el = author_el.find("atom:name", atom_ns)
            if name_el is not None and name_el.text:
                authors.append(re.sub(r"\s+", " ", name_el.text).strip())

        id_el = entry.find("atom:id", atom_ns)
        entry_id = id_el.text.strip() if (id_el is not None and id_el.text) else ""

        pdf_url = ""
        for link_el in entry.findall("atom:link", atom_ns):
            if link_el.attrib.get("title") == "pdf" or link_el.attrib.get("type") == "application/pdf":
                pdf_url = link_el.attrib.get("href", "")

        url = entry_id or pdf_url

        doi_el = entry.find("arxiv:doi", atom_ns)
        doi = doi_el.text.strip() if (doi_el is not None and doi_el.text) else None

        bibtex = generate_bibtex_entry(
            title=title,
            authors=authors,
            year=year,
            url=url,
            doi=doi,
            source="arxiv",
            entry_id=entry_id,
        )

        papers.append({
            "title": title,
            "authors": authors,
            "year": year,
            "published_year": year,
            "abstract": abstract,
            "url": url,
            "doi": doi,
            "bibtex": bibtex,
            "citationStyles": {"bibtex": bibtex},
            "source": "arxiv",
        })

    return papers


def _search_arxiv_package(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """
    Search arXiv using the `arxiv` python library.
    """
    import arxiv

    client = arxiv.Client(
        page_size=max_results,
        delay_seconds=1.5,
        num_retries=3,
    )
    search = arxiv.Search(
        query=query,
        max_results=max_results,
        sort_by=arxiv.SortCriterion.Relevance,
    )

    papers: List[Dict[str, Any]] = []
    for r in client.results(search):
        title = re.sub(r"\s+", " ", r.title).strip() if r.title else ""
        if not title:
            continue

        abstract = re.sub(r"\s+", " ", r.summary).strip() if r.summary else ""
        year = r.published.year if r.published else None
        authors = [re.sub(r"\s+", " ", a.name).strip() for a in r.authors if a.name]
        url = r.entry_id or r.pdf_url or ""
        doi = r.doi

        bibtex = generate_bibtex_entry(
            title=title,
            authors=authors,
            year=year,
            url=url,
            doi=doi,
            source="arxiv",
            entry_id=r.entry_id,
        )

        papers.append({
            "title": title,
            "authors": authors,
            "year": year,
            "published_year": year,
            "abstract": abstract,
            "url": url,
            "doi": doi,
            "bibtex": bibtex,
            "citationStyles": {"bibtex": bibtex},
            "source": "arxiv",
        })

    return papers


def search_arxiv(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """
    Search arXiv academic repository for peer-reviewed papers and preprints.

    Tries the official `arxiv` python package first. If not installed or encountering
    network/client errors, falls back seamlessly to direct XML REST calls to
    http://export.arxiv.org/api/query.

    Extracts:
      - Title
      - Authors
      - Published Year
      - Abstract
      - URL
      - DOI
      - BibTeX citation
    """
    clean_query = query.strip()
    if not clean_query:
        return []

    max_results = max(1, min(max_results, 50))

    try:
        return _search_arxiv_package(clean_query, max_results)
    except Exception as exc:
        logger.warning(f"arxiv library query failed ({exc}); attempting direct XML REST call: {exc}")
        try:
            return _search_arxiv_rest(clean_query, max_results)
        except Exception as rest_exc:
            logger.error(f"Direct arXiv XML REST query also failed: {rest_exc}")
            return []


# ─── 2. Semantic Scholar API Wrapper ─────────────────────────────────────────

def search_semantic_scholar(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """
    Search Semantic Scholar Graph API for academic publications.

    Uses `requests` to query https://api.semanticscholar.org/graph/v1/paper/search.
    Extracts fields:
      - title
      - authors
      - abstract
      - year
      - url
      - citationStyles (specifically BibTeX)
      - doi
    """
    clean_query = query.strip()
    if not clean_query:
        return []

    max_results = max(1, min(max_results, 50))
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": clean_query,
        "limit": max_results,
        "fields": "title,authors,abstract,year,url,citationStyles,externalIds,venue,publicationDate",
    }
    headers = {
        "User-Agent": DEFAULT_USER_AGENT,
    }
    if SEMANTIC_SCHOLAR_API_KEY:
        headers["x-api-key"] = SEMANTIC_SCHOLAR_API_KEY

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=15)
        if resp.status_code == 429:
            logger.warning("Semantic Scholar rate limit reached (HTTP 429).")
            return []
        resp.raise_for_status()

        data = resp.json()
        raw_papers = data.get("data", [])
        if not raw_papers:
            return []

        papers: List[Dict[str, Any]] = []
        for item in raw_papers:
            title = re.sub(r"\s+", " ", item.get("title") or "").strip()
            if not title:
                continue

            abstract = re.sub(r"\s+", " ", item.get("abstract") or "").strip()
            year = item.get("year")
            paper_url = item.get("url") or ""

            # Extract authors list of names
            authors_data = item.get("authors") or []
            authors = [
                re.sub(r"\s+", " ", a["name"]).strip()
                for a in authors_data
                if isinstance(a, dict) and a.get("name")
            ]

            # Extract citationStyles, specifically BibTeX
            citation_styles = item.get("citationStyles") or {}
            bibtex = citation_styles.get("bibtex") if isinstance(citation_styles, dict) else None

            # Extract DOI
            external_ids = item.get("externalIds") or {}
            doi = external_ids.get("DOI") if isinstance(external_ids, dict) else None

            # If BibTeX was not supplied by the API, construct a valid one
            if not bibtex:
                venue = item.get("venue")
                bibtex = generate_bibtex_entry(
                    title=title,
                    authors=authors,
                    year=year,
                    url=paper_url,
                    doi=doi,
                    source="semantic_scholar",
                    journal=venue,
                )
                if isinstance(citation_styles, dict):
                    citation_styles["bibtex"] = bibtex
                else:
                    citation_styles = {"bibtex": bibtex}

            papers.append({
                "title": title,
                "authors": authors,
                "year": year,
                "published_year": year,
                "abstract": abstract,
                "url": paper_url,
                "doi": doi,
                "citationStyles": citation_styles,
                "bibtex": bibtex,
                "source": "semantic_scholar",
            })

        return papers

    except requests.RequestException as req_exc:
        logger.warning(f"Semantic Scholar API request failed: {req_exc}")
        return []
    except Exception as exc:
        logger.error(f"Unexpected error in search_semantic_scholar: {exc}")
        return []


# ─── 3. Literature Cache Integration ─────────────────────────────────────────

def init_literature_cache(db_path: Optional[Path] = None) -> None:
    """
    Initializes the SQLite `literature_cache` table and indexes in workbench.db.
    """
    target_db = (db_path or DB_PATH).resolve()
    target_db.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(str(target_db)) as conn:
        cursor = conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS literature_cache (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                title TEXT NOT NULL,
                authors TEXT NOT NULL,
                year INTEGER,
                abstract TEXT,
                url TEXT,
                doi TEXT,
                bibtex TEXT,
                source TEXT NOT NULL,
                raw_data TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_literature_cache_project ON literature_cache(project_id);"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_literature_cache_doi ON literature_cache(project_id, doi);"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_literature_cache_created ON literature_cache(project_id, created_at DESC);"
        )
        conn.commit()


def save_references(
    project_id: str,
    papers: List[Dict[str, Any]],
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """
    Stores fetched papers into the `literature_cache` table in SQLite (workbench.db).
    Ensures the agent only cites validated papers in the final report generation phase.

    Performs intelligent deduplication against existing cached papers using DOI matching
    and normalized title comparison. If an existing record exists, it enriches any missing
    fields without creating redundant duplicates.

    Returns:
      List[Dict[str, Any]]: The list of saved papers with assigned IDs.
    """
    if not project_id:
        raise ValueError("project_id is required to save references to literature_cache")
    if not papers:
        return []

    target_db = (db_path or DB_PATH).resolve()
    init_literature_cache(target_db)

    saved_records: List[Dict[str, Any]] = []

    with sqlite3.connect(str(target_db)) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Fetch existing references for this project to perform deduplication
        cursor.execute(
            "SELECT id, doi, title, bibtex FROM literature_cache WHERE project_id = ?",
            (project_id,),
        )
        existing_rows = cursor.fetchall()

        # Indexes for fast lookup
        existing_by_doi: Dict[str, Dict[str, Any]] = {}
        existing_by_title: Dict[str, Dict[str, Any]] = {}

        for row in existing_rows:
            row_dict = {"id": row["id"], "doi": row["doi"], "title": row["title"]}
            if row["doi"]:
                existing_by_doi[row["doi"].strip().lower()] = row_dict
            if row["title"]:
                norm_title = re.sub(r"[^a-z0-9]", "", row["title"].lower())
                existing_by_title[norm_title] = row_dict

        for p in papers:
            title = re.sub(r"\s+", " ", p.get("title") or "").strip()
            if not title:
                continue

            # Authors normalization
            raw_authors = p.get("authors", [])
            authors_list: List[str] = []
            if isinstance(raw_authors, list):
                for a in raw_authors:
                    if isinstance(a, str):
                        authors_list.append(re.sub(r"\s+", " ", a).strip())
                    elif isinstance(a, dict) and a.get("name"):
                        authors_list.append(re.sub(r"\s+", " ", a["name"]).strip())
            elif isinstance(raw_authors, str):
                try:
                    loaded = json.loads(raw_authors)
                    if isinstance(loaded, list):
                        authors_list = [re.sub(r"\s+", " ", str(x)).strip() for x in loaded]
                    else:
                        authors_list = [raw_authors.strip()]
                except Exception:
                    authors_list = [a.strip() for a in raw_authors.split(",") if a.strip()]

            # Year normalization
            year_val = p.get("year") if p.get("year") is not None else p.get("published_year")
            year: Optional[int] = None
            if year_val is not None:
                try:
                    year = int(year_val)
                except (ValueError, TypeError):
                    match = re.search(r"(\d{4})", str(year_val))
                    year = int(match.group(1)) if match else None

            abstract = (p.get("abstract") or "").strip()
            url = (p.get("url") or "").strip()
            doi = (p.get("doi") or "").strip() or None
            source = (p.get("source") or "unknown").strip()

            # BibTeX
            bibtex = (p.get("bibtex") or "").strip()
            if not bibtex and isinstance(p.get("citationStyles"), dict):
                bibtex = (p["citationStyles"].get("bibtex") or "").strip()
            if not bibtex:
                bibtex = generate_bibtex_entry(
                    title=title,
                    authors=authors_list,
                    year=year,
                    url=url,
                    doi=doi,
                    source=source,
                )

            raw_data = json.dumps(p, default=str)
            norm_title = re.sub(r"[^a-z0-9]", "", title.lower())
            doi_key = doi.lower() if doi else None

            # Deduplication matching
            existing_match: Optional[Dict[str, Any]] = None
            if doi_key and doi_key in existing_by_doi:
                existing_match = existing_by_doi[doi_key]
            elif norm_title in existing_by_title:
                existing_match = existing_by_title[norm_title]

            if existing_match:
                rec_id = existing_match["id"]
                cursor.execute(
                    """
                    UPDATE literature_cache
                    SET bibtex = COALESCE(NULLIF(bibtex, ''), ?),
                        abstract = COALESCE(NULLIF(abstract, ''), ?),
                        doi = COALESCE(NULLIF(doi, ''), ?),
                        url = COALESCE(NULLIF(url, ''), ?)
                    WHERE id = ?
                    """,
                    (bibtex, abstract, doi, url, rec_id),
                )
            else:
                rec_id = str(uuid.uuid4())
                cursor.execute(
                    """
                    INSERT INTO literature_cache (
                        id, project_id, title, authors, year, abstract,
                        url, doi, bibtex, source, raw_data, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """,
                    (
                        rec_id,
                        project_id,
                        title,
                        json.dumps(authors_list),
                        year,
                        abstract,
                        url,
                        doi,
                        bibtex,
                        source,
                        raw_data,
                    ),
                )
                # Register in local cache for duplicate protection within same batch
                registered_entry = {"id": rec_id, "doi": doi, "title": title}
                if doi_key:
                    existing_by_doi[doi_key] = registered_entry
                existing_by_title[norm_title] = registered_entry

            saved_records.append({
                "id": rec_id,
                "project_id": project_id,
                "title": title,
                "authors": authors_list,
                "year": year,
                "published_year": year,
                "abstract": abstract,
                "url": url,
                "doi": doi,
                "bibtex": bibtex,
                "citationStyles": {"bibtex": bibtex},
                "source": source,
            })

        conn.commit()

    logger.info(
        f"Stored {len(saved_records)} reference(s) into literature_cache for project '{project_id}'"
    )
    return saved_records


def get_cached_references(
    project_id: str,
    limit: int = 50,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """
    Retrieves validated academic references cached for a project,
    sorted by publication year (descending) and creation date.
    """
    if not project_id:
        return []

    target_db = (db_path or DB_PATH).resolve()
    init_literature_cache(target_db)

    with sqlite3.connect(str(target_db)) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, project_id, title, authors, year, abstract, url, doi, bibtex, source, created_at
            FROM literature_cache
            WHERE project_id = ?
            ORDER BY year DESC, created_at DESC
            LIMIT ?
            """,
            (project_id, max(1, limit)),
        )
        rows = cursor.fetchall()

    results: List[Dict[str, Any]] = []
    for r in rows:
        authors: List[str] = []
        try:
            authors = json.loads(r["authors"])
            if not isinstance(authors, list):
                authors = [str(authors)]
        except Exception:
            authors = [a.strip() for a in (r["authors"] or "").split(",") if a.strip()]

        results.append({
            "id": r["id"],
            "project_id": r["project_id"],
            "title": r["title"],
            "authors": authors,
            "year": r["year"],
            "published_year": r["year"],
            "abstract": r["abstract"] or "",
            "url": r["url"] or "",
            "doi": r["doi"],
            "bibtex": r["bibtex"] or "",
            "citationStyles": {"bibtex": r["bibtex"] or ""},
            "source": r["source"],
            "created_at": str(r["created_at"]),
        })

    return results


def search_and_cache_literature(
    project_id: str,
    query: str,
    max_results: int = 5,
    sources: Optional[List[str]] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """
    Convenience orchestrator that searches arXiv and/or Semantic Scholar,
    deduplicates the discovered papers, and saves them directly to the
    `literature_cache` table for the specified project.
    """
    if sources is None:
        sources = ["arxiv", "semantic_scholar"]

    all_papers: List[Dict[str, Any]] = []

    if "arxiv" in sources:
        try:
            arxiv_results = search_arxiv(query, max_results=max_results)
            all_papers.extend(arxiv_results)
        except Exception as exc:
            logger.warning(f"Error querying arXiv in search_and_cache: {exc}")

    if "semantic_scholar" in sources:
        try:
            s2_results = search_semantic_scholar(query, max_results=max_results)
            all_papers.extend(s2_results)
        except Exception as exc:
            logger.warning(f"Error querying Semantic Scholar in search_and_cache: {exc}")

    if not all_papers:
        return []

    return save_references(project_id, all_papers, db_path=db_path)


# ─── Asynchronous Wrappers for FastAPI & LangGraph ───────────────────────────

async def async_search_arxiv(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """Async wrapper for non-blocking search_arxiv execution."""
    return await asyncio.to_thread(search_arxiv, query, max_results)


async def async_search_semantic_scholar(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """Async wrapper for non-blocking search_semantic_scholar execution."""
    return await asyncio.to_thread(search_semantic_scholar, query, max_results)


async def async_save_references(
    project_id: str,
    papers: List[Dict[str, Any]],
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Async wrapper for non-blocking save_references execution."""
    return await asyncio.to_thread(save_references, project_id, papers, db_path)


async def async_get_cached_references(
    project_id: str,
    limit: int = 50,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Async wrapper for non-blocking get_cached_references execution."""
    return await asyncio.to_thread(get_cached_references, project_id, limit, db_path)


async def async_search_and_cache_literature(
    project_id: str,
    query: str,
    max_results: int = 5,
    sources: Optional[List[str]] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Async wrapper for non-blocking search_and_cache_literature execution."""
    return await asyncio.to_thread(
        search_and_cache_literature, project_id, query, max_results, sources, db_path
    )
