"""
Agent package for the Academic & Innovation Copilot Workbench.
"""
from app.agents.state import AgentState
from app.agents.graph import agent_graph, run_agent_stream
from app.agents.synthesis_graph import (
    SynthesisState,
    synthesis_graph,
    outline_planner_node,
    section_drafter_node,
    stitcher_node,
    run_document_synthesis,
    synthesize_document,
)

__all__ = [
    "AgentState",
    "agent_graph",
    "run_agent_stream",
    "SynthesisState",
    "synthesis_graph",
    "outline_planner_node",
    "section_drafter_node",
    "stitcher_node",
    "run_document_synthesis",
    "synthesize_document",
]
