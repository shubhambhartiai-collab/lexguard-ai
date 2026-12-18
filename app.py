import os
from io import BytesIO
import pypdf
import streamlit as st
from agents import run_agent_1_extractor, run_agent_2_auditor, run_agent_3_redliner, build_markdown_report
from sample_contracts import SAMPLE_US_FREELANCE, SAMPLE_UK_TENANCY
from privacy_shield import sanitize_contract_text, format_redaction_summary

st.set_page_config(page_title="LexGuard AI — Enterprise Legal Auditor", page_icon="⚖️", layout="wide")

st.markdown("""
<style>
.risk-badge-high { background-color: #FEE2E2; color: #991B1B; padding: 3px 10px; border-radius: 999px; font-weight: 700; font-size: 0.8rem; border: 1px solid #FCA5A5; }
.risk-badge-medium { background-color: #FEF3C7; color: #92400E; padding: 3px 10px; border-radius: 999px; font-weight: 700; font-size: 0.8rem; border: 1px solid #FCD34D; }
.risk-badge-low { background-color: #DCFCE7; color: #166534; padding: 3px 10px; border-radius: 999px; font-weight: 700; font-size: 0.8rem; border: 1px solid #86EFAC; }
.score-card { background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 100%); color: white; padding: 18px; border-radius: 12px; text-align: center; }
.privacy-banner { background-color: #ECFDF5; border-left: 5px solid #10B981; padding: 12px 16px; border-radius: 8px; color: #065F46; font-size: 0.9rem; margin-bottom: 14px; }
.audit-box { background-color: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 10px; padding: 14px 16px; margin-bottom: 14px; }
.summary-banner { padding: 16px 20px; border-radius: 12px; margin-bottom: 18px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; border: 1px solid #CBD5E1; background: #FFFFFF; }
.grade-pill { padding: 6px 14px; border-radius: 8px; font-weight: 800; font-size: 0.95rem; letter-spacing: 0.3px; }
.judge-badge { background-color: #ECFDF5; color: #065F46; border: 1px solid #A7F3D0; padding: 10px 12px; border-radius: 8px; font-weight: 600; font-size: 0.85rem; margin-bottom: 10px; }
.legal-footer { text-align: center; color: #64748B; font-size: 0.8rem; padding: 18px 0 8px 0; border-top: 1px solid #E2E8F0; margin-top: 32px; }
</style>
""", unsafe_allow_html=True)

def get_server_api_key() -> str:
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        secret_key = st.secrets.get("GEMINI_API_KEY", "")
        return str(secret_key).strip() if secret_key else ""
    except Exception:
        return ""

def extract_text_from_pdf(uploaded_file) -> str:
    reader = pypdf.PdfReader(BytesIO(uploaded_file.read()))
    pages = [page.extract_text() or "" for page in reader.pages]
    text = "\n\n".join(pages).strip()
    if not text:
        raise ValueError("Is PDF mein readable text nahi mila. Shayad yeh scanned image PDF hai—kripya text copy-paste karein ya text-based PDF upload karein.")
    return text

def render_badge(level: str) -> str:
    cls = {"High": "risk-badge-high", "Medium": "risk-badge-medium", "Low": "risk-badge-low"}.get(level, "risk-badge-low")
    return f'<span class="{cls}">{level.upper()} RISK</span>'

def get_risk_grade(score: int):
    if score < 35:
        return "CRITICAL RISK — DO NOT SIGN", "#FEE2E2", "#991B1B"
    elif score < 60:
        return "HIGH RISK — NEGOTIATE FIRST", "#FFEDD5", "#9A3412"
    elif score < 80:
        return "MODERATE RISK — REVIEW TERMS", "#FEF3C7", "#92400E"
    return "LOW RISK — GENERALLY SAFE", "#DCFCE7", "#166534"

def format_friendly_error(err: Exception) -> str:
    msg = str(err).lower()
    if "429" in msg or "quota" in msg or "resource_exhausted" in msg:
        return "⚠️ API Quota/Rate Limit hit ho gayi hai. Kripya kuch seconds baad retry karein ya sidebar mein apna custom Gemini API key daalein."
    if "api_key" in msg or "401" in msg or "403" in msg or "invalid" in msg:
        return "🔑 Gemini API Key invalid ya unauthorized lag rahi hai. Kripya key verify karke dubara try karein."
    return f"❌ Audit run karte waqt ek error aaya: {err}"

if "contract_text" not in st.session_state: st.session_state.contract_text = ""
if "jurisdiction" not in st.session_state: st.session_state.jurisdiction = "US Law (California/New York)"
if "audit_results" not in st.session_state: st.session_state.audit_results = None
if "last_redaction_summary" not in st.session_state: st.session_state.last_redaction_summary = None
if "uploader_key" not in st.session_state: st.session_state.uploader_key = 0

def wipe_session():
    st.session_state.contract_text = ""
    st.session_state.audit_results = None
    st.session_state.last_redaction_summary = None
    st.session_state.uploader_key += 1

# Sidebar: Seamless Judge Demo Mode
with st.sidebar:
    st.title("⚖️ LexGuard AI")
    st.caption("Autonomous 3-Agent Legal Auditor")

    server_key = get_server_api_key()
    custom_key = ""
    if server_key:
        st.markdown(
            '<div class="judge-badge">✅ Live Judge Demo Mode Active (Pre-configured API Key)</div>',
            unsafe_allow_html=True,
        )
        with st.expander("Use Custom API Key"):
            custom_key = st.text_input("Custom Gemini API Key", type="password", placeholder="AIza...")
        api_key = custom_key.strip() if custom_key.strip() else server_key
    else:
        api_key = st.text_input("Gemini API Key", type="password", placeholder="Paste GEMINI_API_KEY here...")

    jurisdiction = st.selectbox(
        "Target Jurisdiction",
        ["US Law (California/New York)", "UK Law (England & Wales)"],
        index=0 if st.session_state.jurisdiction == "US Law (California/New York)" else 1,
    )
    st.session_state.jurisdiction = jurisdiction

    st.divider()
    st.markdown("### 🛡️ Privacy & Security")
    enable_pii_shield = st.toggle(
        "Enable Local PII Redaction Shield (Recommended)",
        value=True,
        help="Automatically strips emails, phone numbers, SSN/NI IDs, bank accounts, and sensitive balances locally before sending text to Gemini.",
    )
    if st.button("🧹 Wipe Session & Clear Memory", type="secondary", use_container_width=True):
        wipe_session()
        st.rerun()

# Header
st.title("⚖️ LexGuard AI")
st.subheader("Autonomous Multi-Agent Contract Risk Auditor")

st.markdown(
    """
    <div class="privacy-banner">
        <strong>🔒 Zero-Retention & No-AI-Training Notice:</strong> Contracts are processed purely in-memory,
        never saved to any database, and never used for AI model training (following paid/zero-retention API standards).
    </div>
    """,
    unsafe_allow_html=True,
)

c1, c2 = st.columns(2)
with c1:
    if st.button("🇺🇸 Load Sample US Freelance Contract (With Hidden Traps)", use_container_width=True):
        st.session_state.contract_text = SAMPLE_US_FREELANCE
        st.session_state.jurisdiction = "US Law (California/New York)"
        st.session_state.audit_results = None
        st.session_state.last_redaction_summary = None
        st.rerun()
with c2:
    if st.button("🇬🇧 Load Sample UK Tenancy Agreement", use_container_width=True):
        st.session_state.contract_text = SAMPLE_UK_TENANCY
        st.session_state.jurisdiction = "UK Law (England & Wales)"
        st.session_state.audit_results = None
        st.session_state.last_redaction_summary = None
        st.rerun()

t1, t2 = st.tabs(["📝 Paste Contract Text", "📄 Upload PDF"])
with t1:
    st.session_state.contract_text = st.text_area("Contract Text", value=st.session_state.contract_text, height=220)
with t2:
    pdf = st.file_uploader("Upload PDF", type=["pdf"], key=f"pdf_uploader_{st.session_state.uploader_key}")
    if pdf:
        try:
            st.session_state.contract_text = extract_text_from_pdf(pdf)
            st.success(f"Extracted {len(st.session_state.contract_text):,} chars in-memory.")
        except Exception as e:
            st.error(f"📄 PDF Read Error: {e}")

if st.session_state.contract_text.strip():
    _, preview_summary = sanitize_contract_text(st.session_state.contract_text)
    if enable_pii_shield:
        st.markdown(
            f"""
            <div class="audit-box">
                <strong>🛡️ Privacy & Security Audit Box (Pre-Flight Local Scan):</strong><br>
                Status: <strong>Active — Local PII Shield Enabled</strong><br>
                Masked before Gemini API transfer: <code>{format_redaction_summary(preview_summary)}</code>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.warning("⚠️ Local PII Redaction Shield is currently OFF. Sensitive personal data may be sent to the Gemini API.")

if st.button("🚀 Run 3-Agent Autonomous Audit", type="primary", use_container_width=True):
    if not api_key:
        st.error("Please enter GEMINI_API_KEY in the sidebar (or configure it in Streamlit Secrets).")
    elif not st.session_state.contract_text.strip():
        st.warning("Please upload a PDF, paste text, or click a Sample button.")
    else:
        text_for_agents = st.session_state.contract_text
        redaction_summary = None
        try:
            with st.status("Running Secure 3-Agent Pipeline...", expanded=True) as status:
                if enable_pii_shield:
                    st.write("🛡️ **Privacy Shield (Local):** Scanning & masking PII in-memory before API call...")
                    text_for_agents, redaction_summary = sanitize_contract_text(text_for_agents)
                    st.write(f"✅ **Privacy Shield Complete:** {format_redaction_summary(redaction_summary)}")
                else:
                    st.write("⚠️ **Privacy Shield Bypassed:** Sending raw contract text.")

                st.write("🔍 **Agent 1:** Extracting clauses from sanitized text...")
                a1 = run_agent_1_extractor(api_key, text_for_agents)
                st.write(f"⚖️ **Agent 2:** Auditing {len(a1.clauses)} clauses under {st.session_state.jurisdiction}...")
                a2 = run_agent_2_auditor(api_key, a1, st.session_state.jurisdiction)
                st.write("✍️ **Agent 3:** Drafting redlines & negotiation email...")
                a3 = run_agent_3_redliner(api_key, a1, a2)
                status.update(label="✅ Secure Audit Complete!", state="complete")

            st.session_state.audit_results = (a1, a2, a3)
            st.session_state.last_redaction_summary = redaction_summary
        except Exception as e:
            st.error(format_friendly_error(e))

if st.session_state.audit_results:
    a1, a2, a3 = st.session_state.audit_results
    st.divider()

    # Executive Visual Summary Banner
    total_clauses = len(a2.audited_clauses)
    pii_masked_count = sum(st.session_state.last_redaction_summary.values()) if st.session_state.last_redaction_summary else 0
    grade_label, grade_bg, grade_fg = get_risk_grade(a2.safety_score)

    st.markdown(
        f"""
        <div class="summary-banner">
            <div><strong>Jurisdiction:</strong> {a2.jurisdiction}</div>
            <div><strong>Clauses Audited:</strong> {total_clauses}</div>
            <div><strong>PII Items Masked:</strong> {pii_masked_count}</div>
            <div class="grade-pill" style="background:{grade_bg}; color:{grade_fg};">{grade_label}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    m1, m2, m3, m4 = st.columns(4)
    color = "#EF4444" if a2.safety_score < 45 else "#F59E0B" if a2.safety_score < 75 else "#10B981"
    m1.markdown(
        f'<div class="score-card"><div>SAFETY SCORE</div>'
        f'<div style="font-size:2.4rem;font-weight:800;color:{color};">{a2.safety_score}/100</div></div>',
        unsafe_allow_html=True,
    )
    m2.metric("🔴 High Risk", sum(1 for c in a2.audited_clauses if c.risk_level == "High"))
    m3.metric("🟡 Medium Risk", sum(1 for c in a2.audited_clauses if c.risk_level == "Medium"))
    m4.metric("🟢 Low Risk", sum(1 for c in a2.audited_clauses if c.risk_level == "Low"))
    st.info(a2.executive_summary)

    st.download_button(
        "📥 Download Complete Audit Report (.md)",
        build_markdown_report(a1, a2, a3),
        file_name="lexguard_audit_report.md",
        use_container_width=True,
    )

    tab1, tab2, tab3 = st.tabs(["⚖️ Risk Audit", "✍️ Redlines", "✉️ Negotiation Email"])
    with tab1:
        for c in a2.audited_clauses:
            with st.container(border=True):
                st.markdown(f"#### {c.clause_id}: {c.clause_title} {render_badge(c.risk_level)}", unsafe_allow_html=True)
                st.markdown(f"**Legal Principle:** *{c.legal_principle_cited}*")
                st.markdown(f"**Analysis:** {c.risk_explanation}")
    with tab2:
        for r in a3.redlines:
            with st.container(border=True):
                st.markdown(f"#### {r.clause_id}: {r.clause_title}")
                rc1, rc2 = st.columns(2)
                rc1.error(r.original_text)
                rc2.success(r.proposed_redline)
    with tab3:
        st.caption("Top-right copy icon par click karke poora email 1 click mein copy karein:")
        full_email_md = f"Subject: {a3.negotiation_email_subject}\n\n{a3.negotiation_email_body}"
        st.code(full_email_md, language="markdown")

st.markdown(
    """
    <div class="legal-footer">
        LexGuard AI provides automated legal risk analysis for informational purposes and does not constitute formal attorney-client representation.
    </div>
    """,
    unsafe_allow_html=True,
)