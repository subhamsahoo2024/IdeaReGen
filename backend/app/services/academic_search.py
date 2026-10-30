"""
Academic Literature Search, Ranking, BibTeX Engine & Literature Cache Service.

Phase 4: Autonomous Literature Review, Novelty Benchmarking & Citations.
Implements:
1. arXiv API Wrapper: Queries arXiv using the `arxiv` library or direct Atom XML REST calls.
   Extracts title, authors, published year, venue ('arXiv'), abstract, URL, DOI, arXiv ID,
   constructs clean citation keys (e.g., 'ahmad2024pacnav'), and standard BibTeX entries.
2. Semantic Scholar API Wrapper: Queries Graph API via requests. Extracts title, authors,
   year, abstract, venue, citationStyles.bibtex, openAccessPdf/url, and DOI.
3. Scoring & Filtering Engine: Uses CPU SentenceTransformerEmbeddingFunction (all-MiniLM-L6-v2)
   to embed project context and papers, computes cosine similarity, filters below threshold,
   tags papers as 'baseline' (>= 0.80) or 'methodology' (0.65 - 0.79), and sorts descending.
4. Literature Cache Integration: Stores validated papers into SQLite `literature_cache`,
   preventing duplicate records by matching DOI or normalized title. Returns LiteratureReference models.
"""

import asyncio
import json
import logging
import math
import os
import re
import sqlite3
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import requests

try:
    import numpy as np
except ImportError:
    np = None

from app.core.config import DB_PATH, SEMANTIC_SCHOLAR_API_KEY
from app.db.models import LiteratureReference

logger = logging.getLogger(__name__)

# Respectful User-Agent header for academic API calls
DEFAULT_USER_AGENT = "AcademicWorkbench/1.0 (academic-research-copilot; mailto:academic-workbench@local)"


# ─── Citation Key & BibTeX Builders ──────────────────────────────────────────

def generate_citation_key(authors: List[str], year: Optional[int], title: str) -> str:
    """
    Constructs a standardized academic citation key: e.g., 'ahmad2024pacnav'.
    Structure: {first_author_lastname}{year}{first_significant_title_word}
    """
    first_author = "author"
    if authors:
        name = str(authors[0]).strip()
        if "," in name:
            last_name = name.split(",")[0].strip()
        else:
            parts = name.split()
            last_name = parts[-1].strip() if parts else "author"
        cleaned_last = re.sub(r"[^a-zA-Z0-9]", "", last_name).lower()
        if cleaned_last:
            first_author = cleaned_last

    yr_str = str(year) if (year and 1900 <= year <= 2099) else "2024"

    stopwords = {
        "a", "an", "the", "on", "in", "for", "of", "and", "with", "to",
        "by", "from", "at", "as", "is", "using", "towards", "via", "based"
    }
    words = re.findall(r"[a-zA-Z0-9]+", (title or "").lower())
    title_key = "paper"
    for w in words:
        if w not in stopwords and len(w) >= 3:
            title_key = w
            break
    if title_key == "paper" and words:
        title_key = words[0]

    return f"{first_author}{yr_str}{title_key}"


def generate_bibtex_entry(
    title: str,
    authors: List[str],
    year: Optional[int],
    citation_key: Optional[str] = None,
    url: Optional[str] = None,
    doi: Optional[str] = None,
    source: str = "arxiv",
    venue: Optional[str] = None,
    entry_id: Optional[str] = None,
) -> str:
    """
    Constructs a clean, valid BibTeX citation string.
    Format:
    @article{citation_key,
      title = {{...}},
      author = {...},
      journal = {...},
      year = {...},
      doi = {...},
      url = {...}
    }
    """
    cite_key = citation_key or generate_citation_key(authors, year, title)
    author_str = " and ".join(authors) if authors else "Unknown"
    clean_title = re.sub(r"\s+", " ", title or "").strip()

    lines = [
        f"@article{{{cite_key},",
        f"  title = {{{{{clean_title}}}}},",
        f"  author = {{{author_str}}},",
    ]
    if venue:
        lines.append(f"  journal = {{{venue}}},")
    elif source == "arxiv":
        lines.append("  journal = {arXiv preprint},")

    if year:
        lines.append(f"  year = {{{year}}},")
    if doi:
        lines.append(f"  doi = {{{doi}}},")
    if url:
        lines.append(f"  url = {{{url}}},")

    if source == "arxiv" and entry_id and "arxiv.org/abs/" in entry_id:
        arxiv_num = entry_id.split("arxiv.org/abs/")[-1].strip()
        lines.append(f"  eprint = {{{arxiv_num}}},")
        lines.append("  archivePrefix = {arXiv},")

    lines.append("}")
    return "\n".join(lines)


def _normalize_academic_url(raw_url: Optional[str]) -> str:
    """Ensures academic URLs use HTTPS and standardizes arXiv URLs."""
    if not raw_url:
        return ""
    url = raw_url.strip()
    if url.startswith("http://arxiv.org"):
        url = url.replace("http://arxiv.org", "https://arxiv.org", 1)
    elif url.startswith("http://export.arxiv.org"):
        url = url.replace("http://export.arxiv.org", "https://arxiv.org", 1)
    elif url.startswith("http://"):
        url = "https://" + url[7:]
    return url


# ─── Cosine Similarity Engine ────────────────────────────────────────────────

def _cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
    """Computes cosine similarity between two numeric vectors."""
    if np is not None:
        a = np.asarray(vec_a, dtype=float)
        b = np.asarray(vec_b, dtype=float)
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return float(np.dot(a, b) / (norm_a * norm_b))

    dot = sum(x * y for x, y in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(x * x for x in vec_a))
    norm_b = math.sqrt(sum(y * y for y in vec_b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(dot / (norm_a * norm_b))


# ─── 1. arXiv API Wrapper ────────────────────────────────────────────────────

def _search_arxiv_rest(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """
    Direct Atom XML REST search against http://export.arxiv.org/api/query.
    Provides a resilient zero-dependency fallback for arXiv retrieval.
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

        url = _normalize_academic_url(entry_id or pdf_url)
        entry_id = _normalize_academic_url(entry_id)

        doi_el = entry.find("arxiv:doi", atom_ns)
        doi = doi_el.text.strip() if (doi_el is not None and doi_el.text) else None

        cite_key = generate_citation_key(authors=authors, year=year, title=title)
        bibtex = generate_bibtex_entry(
            title=title,
            authors=authors,
            year=year,
            citation_key=cite_key,
            url=url,
            doi=doi,
            source="arxiv",
            venue="arXiv",
            entry_id=entry_id,
        )

        papers.append({
            "title": title,
            "authors": authors,
            "year": year,
            "published_year": year,
            "venue": "arXiv",
            "abstract": abstract,
            "url": url,
            "doi": doi,
            "citation_key": cite_key,
            "bibtex": bibtex,
            "citationStyles": {"bibtex": bibtex},
            "source": "arxiv",
        })

    return papers


def _search_arxiv_package(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """Search arXiv using the `arxiv` python library."""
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
        url = _normalize_academic_url(r.entry_id or r.pdf_url or "")
        doi = r.doi

        cite_key = generate_citation_key(authors=authors, year=year, title=title)
        bibtex = generate_bibtex_entry(
            title=title,
            authors=authors,
            year=year,
            citation_key=cite_key,
            url=url,
            doi=doi,
            source="arxiv",
            venue="arXiv",
            entry_id=r.entry_id,
        )

        papers.append({
            "title": title,
            "authors": authors,
            "year": year,
            "published_year": year,
            "venue": "arXiv",
            "abstract": abstract,
            "url": url,
            "doi": doi,
            "citation_key": cite_key,
            "bibtex": bibtex,
            "citationStyles": {"bibtex": bibtex},
            "source": "arxiv",
        })

    return papers


def search_arxiv(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """
    Search arXiv academic repository for peer-reviewed papers and preprints.
    Extracts title, authors, published year, venue, abstract, URL, DOI,
    citation_key, and BibTeX string.
    """
    clean_query = query.strip()
    if not clean_query:
        return []

    max_results = max(1, min(max_results, 50))

    try:
        return _search_arxiv_package(clean_query, max_results)
    except Exception as exc:
        logger.warning(f"arxiv library query failed ({exc}); falling back to direct XML REST: {exc}")
        try:
            return _search_arxiv_rest(clean_query, max_results)
        except Exception as rest_exc:
            logger.error(f"Direct arXiv XML REST query also failed: {rest_exc}")
            return []


# ─── 2. Semantic Scholar API Wrapper ─────────────────────────────────────────

def search_semantic_scholar(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """
    Search Semantic Scholar Graph API for academic publications.
    Extracts title, authors, year, abstract, venue, citationStyles.bibtex,
    openAccessPdf/url, DOI, and citation_key.
    """
    clean_query = query.strip()
    if not clean_query:
        return []

    max_results = max(1, min(max_results, 50))
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": clean_query,
        "limit": max_results,
        "fields": "title,authors,abstract,year,url,citationStyles,externalIds,venue,openAccessPdf,publicationDate",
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

            # Extract openAccessPdf url or default web url
            open_access = item.get("openAccessPdf") or {}
            pdf_url = open_access.get("url") if isinstance(open_access, dict) else ""
            paper_url = pdf_url or item.get("url") or ""

            # Extract authors list
            authors_data = item.get("authors") or []
            authors = [
                re.sub(r"\s+", " ", a["name"]).strip()
                for a in authors_data
                if isinstance(a, dict) and a.get("name")
            ]

            venue = item.get("venue") or "Semantic Scholar"

            # Extract DOI
            external_ids = item.get("externalIds") or {}
            doi = external_ids.get("DOI") if isinstance(external_ids, dict) else None

            cite_key = generate_citation_key(authors=authors, year=year, title=title)

            # Extract or build BibTeX
            citation_styles = item.get("citationStyles") or {}
            bibtex = citation_styles.get("bibtex") if isinstance(citation_styles, dict) else None

            if bibtex:
                # Replace whatever citation key S2 generated with our clean cite_key
                bibtex = re.sub(r"^@[a-zA-Z]+\{[^,]+,", f"@article{{{cite_key},", bibtex.strip())
            else:
                bibtex = generate_bibtex_entry(
                    title=title,
                    authors=authors,
                    year=year,
                    citation_key=cite_key,
                    url=paper_url,
                    doi=doi,
                    source="semantic_scholar",
                    venue=venue,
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
                "venue": venue,
                "abstract": abstract,
                "url": paper_url,
                "doi": doi,
                "citation_key": cite_key,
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


# ─── 3. Local Embedding Scoring & Filtering Engine ───────────────────────────

def score_and_filter_papers(
    project_context: str,
    papers: List[Dict[str, Any]],
    threshold: float = 0.65,
) -> List[Dict[str, Any]]:
    """
    Scores and filters academic papers using local sentence-transformers (all-MiniLM-L6-v2) on CPU.
    - Embeds `project_context` and each paper's `f"{title}. {abstract}"`.
    - Computes cosine similarity.
    - Filters out papers below `threshold`.
    - Tags remaining papers:
        - Score >= 0.80 -> 'baseline'
        - Score 0.65 - 0.79 -> 'methodology'
        - Score < 0.65 -> 'tangential'
    - Attaches `relevance_score` and returns sorted descending by score.
    """
    if not papers:
        return []

    clean_context = (project_context or "").strip()
    if not clean_context:
        # If no context provided, assign default methodology score
        for p in papers:
            p["relevance_score"] = 0.70
            p["category"] = "methodology"
        return sorted(papers, key=lambda x: x.get("year") or 0, reverse=True)

    try:
        from app.services.vector_store import get_embedding_function

        embedding_fn = get_embedding_function()
        paper_texts = [
            f"{p.get('title', '')}. {p.get('abstract', '')}".strip()
            for p in papers
        ]
        all_texts = [clean_context] + paper_texts

        embeddings = embedding_fn(all_texts)
        ctx_vec = embeddings[0]
        paper_vecs = embeddings[1:]

        scored_papers: List[Dict[str, Any]] = []
        for p, p_vec in zip(papers, paper_vecs):
            score = round(_cosine_similarity(ctx_vec, p_vec), 4)

            if score >= 0.80:
                category = "baseline"
            elif score >= 0.65:
                category = "methodology"
            else:
                category = "tangential"

            p_copy = dict(p)
            p_copy["relevance_score"] = score
            p_copy["category"] = category
            scored_papers.append(p_copy)

        # Filter papers meeting threshold
        filtered = [p for p in scored_papers if p["relevance_score"] >= threshold]

        # Resilient fallback: if all were below threshold, keep top 2 so user has literature
        if not filtered and scored_papers:
            scored_papers.sort(key=lambda x: x["relevance_score"], reverse=True)
            filtered = scored_papers[:2]

        filtered.sort(key=lambda x: x.get("relevance_score", 0.0), reverse=True)
        return filtered

    except Exception as exc:
        logger.warning(f"Embedding scoring failed ({exc}); assigning fallback scores: {exc}")
        for p in papers:
            p.setdefault("relevance_score", 0.72)
            p.setdefault("category", "methodology")
        return papers


# ─── 4. SQLite Literature Cache Integration ──────────────────────────────────

def init_literature_cache(db_path: Optional[Path] = None) -> None:
    """
    Initializes and verifies the SQLite `literature_cache` table and indexes.
    Migrates missing Phase 4 columns (citation_key, venue, relevance_score, category) dynamically.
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
                citation_key TEXT,
                title TEXT NOT NULL,
                authors TEXT NOT NULL,
                year INTEGER,
                venue TEXT DEFAULT 'arXiv',
                abstract TEXT,
                url TEXT,
                doi TEXT,
                bibtex TEXT,
                relevance_score REAL DEFAULT 0.0,
                category TEXT DEFAULT 'methodology',
                source TEXT NOT NULL,
                raw_data TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            """
        )
        # Migrate existing tables missing Phase 4 columns
        cursor.execute("PRAGMA table_info(literature_cache);")
        existing_cols = {row[1] for row in cursor.fetchall()}
        col_definitions = {
            "citation_key": "TEXT",
            "venue": "TEXT DEFAULT 'arXiv'",
            "relevance_score": "REAL DEFAULT 0.0",
            "category": "TEXT DEFAULT 'methodology'",
        }
        for col_name, col_type in col_definitions.items():
            if col_name not in existing_cols:
                logger.info(f"Adding missing column '{col_name}' to literature_cache in SQLite...")
                cursor.execute(f"ALTER TABLE literature_cache ADD COLUMN {col_name} {col_type};")

        cursor.execute("CREATE INDEX IF NOT EXISTS idx_lit_project ON literature_cache(project_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_lit_project_citekey ON literature_cache(project_id, citation_key);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_lit_doi ON literature_cache(project_id, doi);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_lit_relevance ON literature_cache(project_id, relevance_score DESC);")
        conn.commit()


def save_literature_references(
    project_id: str,
    papers: List[Dict[str, Any]],
    db_path: Optional[Path] = None,
) -> List[LiteratureReference]:
    """
    Saves or updates accepted papers in SQLite `literature_cache`.
    Prevents duplicate records by matching DOI or normalized title.
    Returns:
      List[LiteratureReference]: Saved SQLAlchemy model instances.
    """
    if not project_id:
        raise ValueError("project_id is required to save references to literature_cache")
    if not papers:
        return []

    target_db = (db_path or DB_PATH).resolve()
    init_literature_cache(target_db)

    saved_instances: List[LiteratureReference] = []

    with sqlite3.connect(str(target_db)) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute(
            "SELECT id, doi, title, bibtex FROM literature_cache WHERE project_id = ?",
            (project_id,),
        )
        existing_rows = cursor.fetchall()

        existing_by_doi: Dict[str, Dict[str, Any]] = {}
        existing_by_title: Dict[str, Dict[str, Any]] = {}

        for row in existing_rows:
            row_dict = {"id": row["id"], "doi": row["doi"], "title": row["title"]}
            if row["doi"]:
                existing_by_doi[row["doi"].strip().lower()] = row_dict
            if row["title"]:
                norm = re.sub(r"[^a-z0-9]", "", row["title"].lower())
                existing_by_title[norm] = row_dict

        for p in papers:
            title = re.sub(r"\s+", " ", p.get("title") or "").strip()
            if not title:
                continue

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

            year_val = p.get("year") if p.get("year") is not None else p.get("published_year")
            year: Optional[int] = None
            if year_val is not None:
                try:
                    year = int(year_val)
                except (ValueError, TypeError):
                    match = re.search(r"(\d{4})", str(year_val))
                    year = int(match.group(1)) if match else None

            venue = (p.get("venue") or "arXiv").strip()
            abstract = (p.get("abstract") or "").strip()
            url = _normalize_academic_url((p.get("url") or "").strip())
            doi = (p.get("doi") or "").strip() or None
            source = (p.get("source") or "unknown").strip()
            relevance_score = float(p.get("relevance_score") or 0.0)
            category = (p.get("category") or "methodology").strip()

            cite_key = p.get("citation_key") or generate_citation_key(authors=authors_list, year=year, title=title)

            bibtex = (p.get("bibtex") or "").strip()
            if not bibtex and isinstance(p.get("citationStyles"), dict):
                bibtex = (p["citationStyles"].get("bibtex") or "").strip()
            if not bibtex:
                bibtex = generate_bibtex_entry(
                    title=title,
                    authors=authors_list,
                    year=year,
                    citation_key=cite_key,
                    url=url,
                    doi=doi,
                    source=source,
                    venue=venue,
                )

            raw_data = json.dumps(p, default=str)
            norm_title = re.sub(r"[^a-z0-9]", "", title.lower())
            doi_key = doi.lower() if doi else None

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
                    SET citation_key = COALESCE(NULLIF(citation_key, ''), ?),
                        venue = COALESCE(NULLIF(venue, ''), ?),
                        bibtex = COALESCE(NULLIF(bibtex, ''), ?),
                        abstract = COALESCE(NULLIF(abstract, ''), ?),
                        doi = COALESCE(NULLIF(doi, ''), ?),
                        url = COALESCE(NULLIF(url, ''), ?),
                        relevance_score = MAX(relevance_score, ?),
                        category = ?
                    WHERE id = ?
                    """,
                    (cite_key, venue, bibtex, abstract, doi, url, relevance_score, category, rec_id),
                )
            else:
                rec_id = str(uuid.uuid4())
                cursor.execute(
                    """
                    INSERT INTO literature_cache (
                        id, project_id, citation_key, title, authors, year, venue, abstract,
                        url, doi, bibtex, relevance_score, category, source, raw_data, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """,
                    (
                        rec_id,
                        project_id,
                        cite_key,
                        title,
                        json.dumps(authors_list),
                        year,
                        venue,
                        abstract,
                        url,
                        doi,
                        bibtex,
                        relevance_score,
                        category,
                        source,
                        raw_data,
                    ),
                )
                registered_entry = {"id": rec_id, "doi": doi, "title": title}
                if doi_key:
                    existing_by_doi[doi_key] = registered_entry
                existing_by_title[norm_title] = registered_entry

            instance = LiteratureReference(
                id=rec_id,
                project_id=project_id,
                citation_key=cite_key,
                title=title,
                authors=json.dumps(authors_list),
                year=year,
                venue=venue,
                abstract=abstract,
                doi=doi,
                url=url,
                bibtex=bibtex,
                relevance_score=relevance_score,
                category=category,
                source=source,
                raw_data=raw_data,
                created_at=datetime.now(timezone.utc),
            )
            saved_instances.append(instance)

        conn.commit()

    logger.info(f"Saved/Updated {len(saved_instances)} literature reference(s) for project '{project_id}'")
    return saved_instances


# Backwards compatibility alias
save_references = save_literature_references


def get_cached_references(
    project_id: str,
    limit: int = 50,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """
    Retrieves validated academic references cached for a project,
    sorted by relevance score (descending), year (descending), and creation date.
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
            SELECT id, project_id, citation_key, title, authors, year, venue, abstract,
                   url, doi, bibtex, relevance_score, category, source, created_at
            FROM literature_cache
            WHERE project_id = ?
            ORDER BY relevance_score DESC, year DESC, created_at DESC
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
            "citation_key": r["citation_key"] or "",
            "title": r["title"],
            "authors": authors,
            "year": r["year"],
            "published_year": r["year"],
            "venue": r["venue"] or "arXiv",
            "abstract": r["abstract"] or "",
            "url": r["url"] or "",
            "doi": r["doi"],
            "bibtex": r["bibtex"] or "",
            "citationStyles": {"bibtex": r["bibtex"] or ""},
            "relevance_score": float(r["relevance_score"] or 0.0),
            "category": r["category"] or "methodology",
            "source": r["source"],
            "created_at": str(r["created_at"]),
        })

    return results


def delete_cached_reference(
    project_id: str,
    paper_id: str,
    db_path: Optional[Path] = None,
) -> bool:
    """Removes a paper from the project literature cache."""
    target_db = (db_path or DB_PATH).resolve()
    init_literature_cache(target_db)

    with sqlite3.connect(str(target_db)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            DELETE FROM literature_cache
            WHERE project_id = ? AND (id = ? OR citation_key = ? OR doi = ?)
            """,
            (project_id, paper_id, paper_id, paper_id),
        )
        deleted = cursor.rowcount > 0
        conn.commit()

    return deleted


def delete_all_cached_references(
    project_id: str,
    db_path: Optional[Path] = None,
) -> int:
    """Removes all saved papers completely from the project literature cache."""
    target_db = (db_path or DB_PATH).resolve()
    init_literature_cache(target_db)

    with sqlite3.connect(str(target_db)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM literature_cache WHERE project_id = ?",
            (project_id,),
        )
        deleted_count = cursor.rowcount
        conn.commit()

    logger.info(f"Purged {deleted_count} literature reference(s) for project '{project_id}'")
    return deleted_count


def search_and_cache_literature(
    project_id: str,
    query: str,
    max_results: int = 5,
    sources: Optional[List[str]] = None,
    project_context: Optional[str] = None,
    threshold: float = 0.65,
    db_path: Optional[Path] = None,
) -> List[LiteratureReference]:
    """
    Searches arXiv and Semantic Scholar, scores & filters papers using local embeddings,
    and caches validated papers directly into SQLite `literature_cache`.
    """
    if sources is None:
        sources = ["arxiv", "semantic_scholar"]

    all_papers: List[Dict[str, Any]] = []

    if "arxiv" in sources:
        try:
            arxiv_results = search_arxiv(query, max_results=max_results)
            all_papers.extend(arxiv_results)
        except Exception as exc:
            logger.warning(f"Error querying arXiv: {exc}")

    if "semantic_scholar" in sources:
        try:
            s2_results = search_semantic_scholar(query, max_results=max_results)
            all_papers.extend(s2_results)
        except Exception as exc:
            logger.warning(f"Error querying Semantic Scholar: {exc}")

    if not all_papers:
        return []

    # Score and filter if project context is available
    if project_context:
        filtered = score_and_filter_papers(project_context, all_papers, threshold=threshold)
    else:
        filtered = score_and_filter_papers(query, all_papers, threshold=threshold)

    return save_literature_references(project_id, filtered, db_path=db_path)


# ─── Asynchronous Wrappers for FastAPI & LangGraph ───────────────────────────

async def async_search_arxiv(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    return await asyncio.to_thread(search_arxiv, query, max_results)


async def async_search_semantic_scholar(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    return await asyncio.to_thread(search_semantic_scholar, query, max_results)


async def async_score_and_filter_papers(
    project_context: str,
    papers: List[Dict[str, Any]],
    threshold: float = 0.65,
) -> List[Dict[str, Any]]:
    return await asyncio.to_thread(score_and_filter_papers, project_context, papers, threshold)


async def async_save_literature_references(
    project_id: str,
    papers: List[Dict[str, Any]],
    db_path: Optional[Path] = None,
) -> List[LiteratureReference]:
    return await asyncio.to_thread(save_literature_references, project_id, papers, db_path)


# Backwards compatibility alias
async_save_references = async_save_literature_references


async def async_get_cached_references(
    project_id: str,
    limit: int = 50,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    return await asyncio.to_thread(get_cached_references, project_id, limit, db_path)


async def async_delete_cached_reference(
    project_id: str,
    paper_id: str,
    db_path: Optional[Path] = None,
) -> bool:
    return await asyncio.to_thread(delete_cached_reference, project_id, paper_id, db_path)


async def async_delete_all_cached_references(
    project_id: str,
    db_path: Optional[Path] = None,
) -> int:
    return await asyncio.to_thread(delete_all_cached_references, project_id, db_path)


async def async_search_and_cache_literature(
    project_id: str,
    query: str,
    max_results: int = 5,
    sources: Optional[List[str]] = None,
    project_context: Optional[str] = None,
    threshold: float = 0.65,
    db_path: Optional[Path] = None,
) -> List[LiteratureReference]:
    return await asyncio.to_thread(
        search_and_cache_literature,
        project_id,
        query,
        max_results,
        sources,
        project_context,
        threshold,
        db_path,
    )
