"""
Isolated Per-Project Knowledge Graph Service.
Manages NetworkX MultiDiGraph persistence, Ollama JSON extraction with cloud fallback,
candidate decision governance, 2-hop subgraph retrieval, and React Flow serialization.
"""
import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import networkx as nx

from app.core.config import (
    DB_PATH,
    LOCAL_TEXT_MODEL,
    OLLAMA_BASE_URL,
    OLLAMA_NUM_CTX,
    OLLAMA_NUM_THREAD,
)
import sqlite3
from app.core.storage import get_project_dir
from app.schemas.graph import EntityCategory, GraphExtractionPayload

logger = logging.getLogger(__name__)

TEXT_MODEL = LOCAL_TEXT_MODEL or "qwen2.5:3b"


class ProjectGraphService:
    def __init__(self, project_id: str):
        self.project_id = project_id
        self.project_dir = get_project_dir(project_id)
        self.project_dir.mkdir(parents=True, exist_ok=True)
        self.graph_path = self.project_dir / "knowledge_graph.json"

    @staticmethod
    def _normalize_id(category: str, label: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "_", label.strip().lower()).strip("_")
        return f"{category.lower()}:{slug}"

    # ---------------------------------------------------------
    # 1. Create / Load / Save Isolated Project Graph
    # ---------------------------------------------------------
    def load_graph(self) -> nx.MultiDiGraph:
        if not self.graph_path.exists():
            G = nx.MultiDiGraph()
            self.save_graph(G)
            return G

        try:
            with open(self.graph_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return nx.node_link_graph(data, directed=True, multigraph=True, edges="edges")
        except Exception as exc:
            logger.warning(
                f"Failed to load knowledge graph from {self.graph_path} ({exc}); initializing empty graph."
            )
            G = nx.MultiDiGraph()
            return G

    def save_graph(self, G: nx.MultiDiGraph) -> None:
        try:
            data = nx.node_link_data(G, edges="edges")
            with open(self.graph_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception as exc:
            logger.error(f"Failed to save knowledge graph for project '{self.project_id}': {exc}")

    # ---------------------------------------------------------
    # 2. Extract Entities & Relations via Ollama JSON Mode
    # ---------------------------------------------------------
    async def extract_from_text(
        self,
        text: str,
        source_type: str,          # "pdf", "chat", "document", "diagram"
        source_name: str,          # e.g., "paper.pdf" or "chat_turn"
        page_number: Optional[int] = None,
        speaker_role: str = "user" # "user" or "assistant"
    ) -> Dict[str, Any]:
        """
        Calls qwen2.5:3b in strict JSON mode to extract 6-category triples
        and merges them into the project's NetworkX graph.
        Includes automatic fallback to cloud LLM if Ollama is unreachable.
        """
        if not text or len(text.strip()) < 25:
            return {"added_entities": 0, "added_relations": 0}

        # Clamp input text to ~1,200 words (~4,500 chars) to stay safely inside num_ctx=2048
        clamped_text = text[:4500]

        system_prompt = (
            "You are a precise knowledge-graph extractor for an academic engineering workbench. "
            "Extract ONLY concrete technical facts, requirements, or decisions from the text. "
            "Ignore greetings or filler. "
            "Allowed categories: ProjectIdea, ResearchPaper, Technology, Conversation, Decision, Requirement. "
            "Return ONLY valid JSON matching this exact schema:\n"
            "{\n"
            '  "entities": [{"label": "string", "category": "Technology", "reason_or_detail": "string"}],\n'
            '  "relations": [{"source_label": "string", "source_category": "Technology", '
            '"relation": "SOLVES", "target_label": "string", "target_category": "ProjectIdea"}]\n'
            "}"
        )

        raw_content: Optional[str] = None

        # 1. Try local Ollama in strict JSON mode
        try:
            payload = {
                "model": TEXT_MODEL,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"Extract entities and relationships:\n\n{clamped_text}"},
                ],
                "format": "json",
                "stream": False,
                "keep_alive": "60s",  # Keep hot during batch PDF loops
                "options": {
                    "temperature": 0.1,
                    "num_ctx": OLLAMA_NUM_CTX or 2048,
                    "num_thread": OLLAMA_NUM_THREAD or 4,
                },
            }

            async with httpx.AsyncClient(timeout=90.0) as client:
                base_url = (OLLAMA_BASE_URL or "http://localhost:11434").rstrip("/")
                response = await client.post(f"{base_url}/api/chat", json=payload)
                if response.status_code == 200:
                    raw_content = response.json().get("message", {}).get("content", "")
        except Exception as ollama_err:
            logger.debug(f"Ollama local extraction failed or unreachable ({ollama_err}); checking cloud fallback.")

        # 2. Cloud Fallback (Gemini or Groq) if Ollama didn't return content
        if not raw_content:
            try:
                from app.agents.model_provider import get_fallback_llm
                from langchain_core.messages import SystemMessage, HumanMessage

                fallback_llm = get_fallback_llm(streaming=False, temperature=0.1)
                msgs = [
                    SystemMessage(content=system_prompt),
                    HumanMessage(content=f"Extract entities and relationships from this text:\n\n{clamped_text}"),
                ]
                resp = await fallback_llm.ainvoke(msgs)
                content_str = resp.content if isinstance(resp.content, str) else str(resp.content)
                # Extract JSON block if surrounded by markdown code fences
                json_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", content_str)
                raw_content = json_match.group(1) if json_match else content_str
            except Exception as cloud_err:
                logger.warning(f"Cloud fallback extraction failed ({cloud_err})")

        if not raw_content:
            logger.warning(f"Could not extract knowledge graph triples from source '{source_name}'.")
            return {"added_entities": 0, "added_relations": 0}

        try:
            parsed = GraphExtractionPayload.model_validate_json(raw_content)
        except Exception as parse_err:
            logger.warning(f"Failed to parse extraction JSON ({parse_err}). Content: {raw_content[:200]}")
            return {"added_entities": 0, "added_relations": 0}

        # AI suggestions in chat must require human confirmation before becoming confirmed Decisions
        default_status = (
            "candidate"
            if (source_type == "chat" and speaker_role == "assistant")
            else "confirmed"
        )

        return self.upsert_extraction(
            extraction=parsed,
            source_name=source_name,
            page_number=page_number,
            status=default_status,
        )

    def upsert_extraction(
        self,
        extraction: GraphExtractionPayload,
        source_name: str,
        page_number: Optional[int],
        status: str = "confirmed",
    ) -> Dict[str, int]:
        G = self.load_graph()
        provenance_entry = {"source": source_name, "page": page_number}

        added_entities = 0
        for ent in extraction.entities:
            if not ent.label or not ent.label.strip():
                continue
            node_id = self._normalize_id(ent.category, ent.label)
            if G.has_node(node_id):
                existing_sources = G.nodes[node_id].get("sources", [])
                if provenance_entry not in existing_sources:
                    existing_sources.append(provenance_entry)
                G.nodes[node_id]["sources"] = existing_sources
                if ent.reason_or_detail and not G.nodes[node_id].get("detail"):
                    G.nodes[node_id]["detail"] = ent.reason_or_detail
            else:
                G.add_node(
                    node_id,
                    label=ent.label.strip(),
                    category=ent.category,
                    detail=ent.reason_or_detail or "",
                    status=status,
                    sources=[provenance_entry],
                )
                added_entities += 1

        added_relations = 0
        for rel in extraction.relations:
            if not rel.source_label.strip() or not rel.target_label.strip():
                continue
            src_id = self._normalize_id(rel.source_category, rel.source_label)
            tgt_id = self._normalize_id(rel.target_category, rel.target_label)

            # Ensure endpoint nodes exist even if omitted from entities list
            if not G.has_node(src_id):
                G.add_node(
                    src_id,
                    label=rel.source_label.strip(),
                    category=rel.source_category,
                    detail="",
                    status=status,
                    sources=[provenance_entry],
                )
                added_entities += 1
            if not G.has_node(tgt_id):
                G.add_node(
                    tgt_id,
                    label=rel.target_label.strip(),
                    category=rel.target_category,
                    detail="",
                    status=status,
                    sources=[provenance_entry],
                )
                added_entities += 1

            rel_key = rel.relation.strip().upper().replace(" ", "_")
            if not G.has_edge(src_id, tgt_id, key=rel_key):
                G.add_edge(
                    src_id,
                    tgt_id,
                    key=rel_key,
                    relation=rel_key,
                    source_doc=source_name,
                    page=page_number,
                )
                added_relations += 1

        self.save_graph(G)
        return {"added_entities": added_entities, "added_relations": added_relations}

    # ---------------------------------------------------------
    # 3. Confirm or Reject Candidate AI Decisions
    # ---------------------------------------------------------
    def update_node_status(
        self, node_id: str, approved: bool, updated_label: Optional[str] = None
    ) -> bool:
        G = self.load_graph()
        if not G.has_node(node_id):
            return False

        if not approved:
            G.remove_node(node_id)
        else:
            G.nodes[node_id]["status"] = "confirmed"
            if updated_label:
                G.nodes[node_id]["label"] = updated_label.strip()

        self.save_graph(G)
        return True

    # ---------------------------------------------------------
    # 4. 2-Hop Subgraph Retrieval for Chat & Document Synthesis
    # ---------------------------------------------------------
    def query_subgraph_context(self, query: str, max_hops: int = 2, max_lines: int = 20) -> str:
        """
        Finds matching nodes in the project graph, traverses 2 hops,
        and formats verified relationships + provenance for LLM prompt injection.
        """
        G = self.load_graph()
        if G.number_of_nodes() == 0:
            return ""

        query_tokens = set(re.findall(r"[a-z0-9]{3,}", query.lower()))
        seed_nodes = []

        for node_id, attrs in G.nodes(data=True):
            # Always include confirmed Decisions and Requirements as high-priority anchors
            if attrs.get("category") in ("Decision", "Requirement") and attrs.get("status") == "confirmed":
                seed_nodes.append(node_id)
                continue

            label_tokens = set(re.findall(r"[a-z0-9]{3,}", attrs.get("label", "").lower()))
            if query_tokens & label_tokens:
                seed_nodes.append(node_id)

        if not seed_nodes:
            return ""

        undirected = G.to_undirected()
        relevant_nodes = set()
        for seed in seed_nodes[:8]:
            try:
                lengths = nx.single_source_shortest_path_length(undirected, seed, cutoff=max_hops)
                relevant_nodes.update(lengths.keys())
            except Exception:
                relevant_nodes.add(seed)

        subgraph = G.subgraph(relevant_nodes)
        lines: List[str] = []

        # Prioritize confirmed nodes first
        for u, v, _, edge_attrs in subgraph.edges(keys=True, data=True):
            u_data = G.nodes[u]
            v_data = G.nodes[v]
            if u_data.get("status") == "candidate" or v_data.get("status") == "candidate":
                continue

            rel = edge_attrs.get("relation", "RELATED_TO")
            src_doc = edge_attrs.get("source_doc") or edge_attrs.get("source") or "unknown"
            page = edge_attrs.get("page")
            cite_tag = f"{src_doc}, p.{page}" if page else src_doc

            lines.append(
                f"- [{u_data.get('category', 'Entity')}] {u_data.get('label', u)} --({rel})--> "
                f"[{v_data.get('category', 'Entity')}] {v_data.get('label', v)} (Source: {cite_tag})"
            )
            if len(lines) >= max_lines:
                break

        if not lines:
            return ""

        return "Verified Project Knowledge Graph Connections:\n" + "\n".join(lines)

    # ---------------------------------------------------------
    # 5. Export Payload for React Flow / Graph Visualization
    # ---------------------------------------------------------
    def to_react_flow(self) -> Dict[str, Any]:
        G = self.load_graph()
        nodes = []
        for idx, (node_id, attrs) in enumerate(G.nodes(data=True)):
            nodes.append({
                "id": node_id,
                "type": "knowledgeNode",
                "position": {"x": (idx % 5) * 260, "y": (idx // 5) * 140},
                "data": {
                    "label": attrs.get("label", node_id),
                    "category": attrs.get("category", "Technology"),
                    "detail": attrs.get("detail", ""),
                    "status": attrs.get("status", "confirmed"),
                    "sources": attrs.get("sources", []),
                },
            })

        edges = []
        for idx, (u, v, key, attrs) in enumerate(G.edges(keys=True, data=True)):
            edges.append({
                "id": f"e-{idx}-{u}-{v}",
                "source": u,
                "target": v,
                "label": attrs.get("relation", str(key)),
                "data": {
                    "source": attrs.get("source_doc") or attrs.get("source"),
                    "page": attrs.get("page"),
                },
            })

        return {"nodes": nodes, "edges": edges}

    # ---------------------------------------------------------
    # 6. Build / Backfill from Preexisting Project Assets & Chat
    # ---------------------------------------------------------
    async def build_from_project_assets(
        self,
        db_session: Optional[Any] = None,
        clear_existing: bool = False,
    ) -> Dict[str, Any]:
        """
        Backfills and builds the knowledge graph for a preexisting project
        by scanning all its saved ProjectArtifact records (PDFs, notes, diagrams)
        and historical ChatMessage turns in SQLite.
        """
        if clear_existing:
            G_empty = nx.MultiDiGraph()
            self.save_graph(G_empty)

        # 1. Fetch artifacts for this project
        artifacts = []
        if db_session is not None and hasattr(db_session, "execute"):
            try:
                from sqlalchemy import select
                from app.db.models import ProjectArtifact
                stmt = select(ProjectArtifact).where(ProjectArtifact.project_id == self.project_id)
                res = await db_session.execute(stmt)
                artifacts = list(res.scalars().all())
            except Exception as db_err:
                logger.debug(f"Direct session artifact query failed ({db_err}); using sqlite3 fallback.")

        if not artifacts:
            try:
                conn = sqlite3.connect(str(DB_PATH.resolve()))
                conn.row_factory = sqlite3.Row
                cur = conn.cursor()
                cur.execute(
                    "SELECT id, file_name, file_type, file_path, summary FROM project_artifacts WHERE project_id = ?",
                    (self.project_id,),
                )
                rows = cur.fetchall()
                conn.close()
                artifacts = [
                    type("ArtifactObj", (), {
                        "id": r["id"],
                        "file_name": r["file_name"],
                        "file_type": r["file_type"],
                        "file_path": r["file_path"],
                        "summary": r["summary"],
                    })()
                    for r in rows
                ]
            except Exception as sql_err:
                logger.warning(f"Failed to fetch artifacts via sqlite3 for '{self.project_id}': {sql_err}")

        # 2. Fetch chat messages for this project
        messages = []
        if db_session is not None and hasattr(db_session, "execute"):
            try:
                from sqlalchemy import select
                from app.db.models import ChatMessage
                stmt_m = (
                    select(ChatMessage)
                    .where(ChatMessage.project_id == self.project_id)
                    .order_by(ChatMessage.timestamp.asc())
                )
                res_m = await db_session.execute(stmt_m)
                messages = list(res_m.scalars().all())
            except Exception as db_err:
                logger.debug(f"Direct session message query failed ({db_err}); using sqlite3 fallback.")

        if not messages:
            try:
                conn = sqlite3.connect(str(DB_PATH.resolve()))
                conn.row_factory = sqlite3.Row
                cur = conn.cursor()
                cur.execute(
                    "SELECT id, role, content FROM chat_messages WHERE project_id = ? ORDER BY timestamp ASC",
                    (self.project_id,),
                )
                rows = cur.fetchall()
                conn.close()
                messages = [
                    type("MessageObj", (), {
                        "id": r["id"],
                        "role": r["role"],
                        "content": r["content"],
                    })()
                    for r in rows
                ]
            except Exception as sql_err:
                logger.warning(f"Failed to fetch messages via sqlite3 for '{self.project_id}': {sql_err}")

        # 3. Process each artifact
        processed_artifacts = 0
        for art in artifacts:
            fname = getattr(art, "file_name", "") or "artifact"
            ftype = (getattr(art, "file_type", "") or "").lower()
            fpath_raw = getattr(art, "file_path", None)
            fpath = Path(fpath_raw) if fpath_raw else None
            summary = getattr(art, "summary", None)

            # Diagram / image summary
            if ftype == "image" or any(fname.lower().endswith(ext) for ext in [".png", ".jpg", ".jpeg", ".webp", ".svg"]):
                if summary and len(summary.strip()) >= 25:
                    await self.extract_from_text(
                        text=summary,
                        source_type="diagram",
                        source_name=fname,
                        speaker_role="user",
                    )
                    processed_artifacts += 1
                continue

            # PDF document
            if ftype == "pdf" or fname.lower().endswith(".pdf"):
                if fpath and fpath.exists() and fpath.is_file():
                    try:
                        try:
                            import pymupdf as fitz
                        except ImportError:
                            import fitz
                        doc = fitz.open(str(fpath))
                        max_pages = min(len(doc), 20)
                        extracted_any = False
                        for pno in range(max_pages):
                            ptxt = doc[pno].get_text().strip()
                            if len(ptxt) >= 35:
                                await self.extract_from_text(
                                    text=ptxt,
                                    source_type="pdf",
                                    source_name=fname,
                                    page_number=pno + 1,
                                    speaker_role="user",
                                )
                                extracted_any = True
                        if extracted_any:
                            processed_artifacts += 1
                    except Exception as pdf_err:
                        logger.warning(f"Error backfilling PDF '{fname}': {pdf_err}")
                continue

            # Text notes, markdown, code, docx
            if fpath and fpath.exists() and fpath.is_file():
                try:
                    from app.services.document_parser import extract_document_text
                    raw_text = extract_document_text(str(fpath))
                    if raw_text and len(raw_text.strip()) >= 35:
                        await self.extract_from_text(
                            text=raw_text[:4500],
                            source_type="document",
                            source_name=fname,
                            speaker_role="user",
                        )
                        processed_artifacts += 1
                except Exception as doc_err:
                    logger.warning(f"Error backfilling document '{fname}': {doc_err}")

        # 4. Process historical chat turns
        decision_re = re.compile(
            r"\b(decided|decision|use|using|chose|choose|select|require|requirement|constraint|instead of|opted for|will implement|architecture|stack|framework|library|database)\b",
            re.IGNORECASE,
        )
        processed_messages = 0
        for msg in messages:
            content = (getattr(msg, "content", "") or "").strip()
            if len(content) < 30:
                continue
            role = (getattr(msg, "role", "user") or "user").lower()

            if role == "user" and decision_re.search(content):
                await self.extract_from_text(
                    text=content,
                    source_type="chat",
                    source_name="conversation",
                    speaker_role="user",
                )
                processed_messages += 1
            elif role == "assistant" and len(content) >= 50 and decision_re.search(content):
                await self.extract_from_text(
                    text=content,
                    source_type="chat",
                    source_name="conversation",
                    speaker_role="assistant",
                )
                processed_messages += 1

        G = self.load_graph()
        return {
            "status": "completed",
            "project_id": self.project_id,
            "artifacts_processed": processed_artifacts,
            "messages_processed": processed_messages,
            "total_nodes": G.number_of_nodes(),
            "total_edges": G.number_of_edges(),
        }


async def rebuild_all_project_graphs() -> List[Dict[str, Any]]:
    """
    Scans SQLite for all projects and builds/backfills their Knowledge Graphs.
    Useful for batch updating all preexisting workspaces.
    """
    try:
        conn = sqlite3.connect(str(DB_PATH.resolve()))
        cur = conn.cursor()
        cur.execute("SELECT id FROM projects")
        rows = cur.fetchall()
        conn.close()
    except Exception as exc:
        logger.error(f"Failed to query projects for graph rebuild: {exc}")
        return []

    results = []
    for (p_id,) in rows:
        svc = ProjectGraphService(p_id)
        res = await svc.build_from_project_assets(clear_existing=False)
        results.append(res)
    return results


if __name__ == "__main__":
    import asyncio
    import sys

    print("Running Knowledge Graph batch backfill CLI...")
    if "--all" in sys.argv:
        all_results = asyncio.run(rebuild_all_project_graphs())
        print(f"Batch rebuild completed for {len(all_results)} projects: {all_results}")
    elif "--project" in sys.argv:
        idx = sys.argv.index("--project")
        if idx + 1 < len(sys.argv):
            pid = sys.argv[idx + 1]
            svc = ProjectGraphService(pid)
            res = asyncio.run(svc.build_from_project_assets(clear_existing=False))
            print(f"Rebuild completed for project '{pid}': {res}")
        else:
            print("Error: Missing project ID after --project flag")
    else:
        print("Usage: python -m app.services.graph_service [--all | --project <project_id>]")
