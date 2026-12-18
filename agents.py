from typing import List, Literal, Optional, Type, TypeVar
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

T = TypeVar("T", bound=BaseModel)

# Default fallback priority (latest Flash / Lite first)
PREFERRED_MODELS = [
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.0-flash-lite",
    "gemini-2.0-flash",
    "gemini-flash-latest",
]

class ExtractedClause(BaseModel):
    clause_id: str = Field(description="Unique identifier, e.g., C1, C2, C3")
    category: Literal[
        "Payment Terms",
        "Termination",
        "Liability/Indemnity",
        "Intellectual Property",
        "Governing Law",
        "Hidden Fees",
        "Other Key Clause",
    ]
    clause_title: str = Field(description="Short descriptive title of the clause")
    verbatim_text: str = Field(description="Exact text extracted from the contract")
    summary: str = Field(description="1-sentence plain-English summary of what this clause does")

class Agent1Output(BaseModel):
    contract_title: str
    parties_involved: str
    clauses: List[ExtractedClause]

class AuditedClause(BaseModel):
    clause_id: str
    category: str
    clause_title: str
    verbatim_text: str
    risk_level: Literal["High", "Medium", "Low"]
    legal_principle_cited: str
    risk_explanation: str
    financial_or_legal_impact: str

class Agent2Output(BaseModel):
    jurisdiction: str
    safety_score: int = Field(ge=0, le=100)
    executive_summary: str
    audited_clauses: List[AuditedClause]

class RedlinedClause(BaseModel):
    clause_id: str
    clause_title: str
    risk_level: Literal["High", "Medium"]
    original_text: str
    proposed_redline: str
    negotiation_rationale: str

class Agent3Output(BaseModel):
    redlines: List[RedlinedClause]
    negotiation_email_subject: str
    negotiation_email_body: str

def _get_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)

def _discover_working_models(client: genai.Client) -> List[str]:
    """Automatically discovers latest active Flash/Lite Gemini models from your API key."""
    discovered = []
    try:
        for m in client.models.list():
            name = (m.name or "").replace("models/", "")
            methods = getattr(m, "supported_actions", None) or getattr(m, "supported_generation_methods", None) or []
            if "gemini" in name.lower() and "generateContent" in methods:
                # Prioritize flash & lite models (fast, cheap, high quota)
                if "flash" in name.lower() or "lite" in name.lower():
                    discovered.append(name)
        # Sort descending so newer versions (e.g. 3.x > 2.5 > 2.0) come first
        discovered.sort(reverse=True)
    except Exception:
        pass

    # Combine discovered latest models + preferred fallbacks without duplicates
    ordered = []
    for model_name in discovered + PREFERRED_MODELS:
        if model_name not in ordered:
            ordered.append(model_name)
    return ordered

def _generate_with_auto_fallback(
    client: genai.Client,
    contents: str,
    system_instruction: str,
    schema: Type[T],
    temperature: float = 0.2,
) -> T:
    """Tries the newest available Gemini model and auto-switches on error/404/429."""
    candidates = _discover_working_models(client)
    last_error: Optional[Exception] = None

    for model_name in candidates:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=schema,
                    temperature=temperature,
                ),
            )
            if response and response.text:
                return schema.model_validate_json(response.text)
        except Exception as e:
            last_error = e
            continue

    raise RuntimeError(f"Koi bhi Gemini model response nahi de paaya. Last error: {last_error}")

def run_agent_1_extractor(api_key: str, contract_text: str) -> Agent1Output:
    client = _get_client(api_key)
    system_instruction = (
        "You are Agent 1 (Clause Extractor & Classifier) inside LexGuard AI. "
        "Extract every key clause into the required structured categories: Payment Terms, "
        "Termination, Liability/Indemnity, Intellectual Property, Governing Law, Hidden Fees, "
        "or Other Key Clause. Preserve verbatim wording accurately."
    )
    prompt = f"Extract and classify all key clauses:\n\n{contract_text}"
    return _generate_with_auto_fallback(client, prompt, system_instruction, Agent1Output, temperature=0.1)

def run_agent_2_auditor(api_key: str, agent1_state: Agent1Output, jurisdiction: str) -> Agent2Output:
    client = _get_client(api_key)
    system_instruction = (
        f"You are Agent 2 (Senior Legal Risk Auditor) specializing in {jurisdiction}. "
        "Evaluate every clause for hidden traps, one-sided obligations, and unfair terms. "
        "Cite relevant US or UK legal principles (e.g., Unconscionability, CA Bus. & Prof. Code § 16600, "
        "UK Unfair Contract Terms Act 1977, Tenant Fees Act 2019, Housing Act 2004). "
        "Assign Risk Level (High, Medium, Low) and compute an honest Safety Score (0-100)."
    )
    prompt = f"Audit these clauses under {jurisdiction}:\n\n{agent1_state.model_dump_json(indent=2)}"
    return _generate_with_auto_fallback(client, prompt, system_instruction, Agent2Output, temperature=0.2)

def run_agent_3_redliner(api_key: str, agent1_state: Agent1Output, agent2_state: Agent2Output) -> Agent3Output:
    client = _get_client(api_key)
    flagged = [c for c in agent2_state.audited_clauses if c.risk_level in ("High", "Medium")]
    if not flagged:
        return Agent3Output(
            redlines=[],
            negotiation_email_subject=f"Review Complete: {agent1_state.contract_title}",
            negotiation_email_body="Hi,\n\nThe agreement looks balanced and fair. I am ready to proceed.\n\nBest regards,",
        )
    flagged_json = [c.model_dump() for c in flagged]
    system_instruction = (
        "You are Agent 3 (Autonomous Redline & Negotiation Drafter). "
        "For every High and Medium risk clause, draft fair protective replacement wording (Redline) "
        "and a polite, ready-to-send negotiation email."
    )
    prompt = f"Contract: {agent1_state.contract_title}\nJurisdiction: {agent2_state.jurisdiction}\nFlagged Clauses:\n{flagged_json}"
    return _generate_with_auto_fallback(client, prompt, system_instruction, Agent3Output, temperature=0.3)

def build_markdown_report(agent1: Agent1Output, agent2: Agent2Output, agent3: Agent3Output) -> str:
    lines = [
        "# LexGuard AI — Legal & Contract Risk Audit Report",
        f"**Contract:** {agent1.contract_title}  ",
        f"**Parties:** {agent1.parties_involved}  ",
        f"**Jurisdiction:** {agent2.jurisdiction}  ",
        f"**Safety Score:** {agent2.safety_score}/100  ",
        "", "## Executive Summary", agent2.executive_summary, "", "## Clause-by-Clause Risk Audit",
    ]
    for c in agent2.audited_clauses:
        lines.extend([
            f"### {c.clause_id} — {c.clause_title} [{c.risk_level.upper()} RISK]",
            f"- **Legal Principle:** {c.legal_principle_cited}",
            f"- **Analysis:** {c.risk_explanation}",
            f"- **Impact:** {c.financial_or_legal_impact}",
            f"> *Original:* {c.verbatim_text}", "",
        ])
    lines.append("## Proposed Redlines")
    for r in agent3.redlines:
        lines.extend([
            f"### {r.clause_id} — {r.clause_title}",
            f"**Original:**\n> {r.original_text}", "",
            f"**Redline:**\n> {r.proposed_redline}", "",
            f"**Rationale:** {r.negotiation_rationale}", "",
        ])
    lines.extend(["## Negotiation Email", f"**Subject:** {agent3.negotiation_email_subject}", "", agent3.negotiation_email_body])
    return "\n".join(lines)
