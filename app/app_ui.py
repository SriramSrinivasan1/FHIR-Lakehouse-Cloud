"""
================================================================================
FILE: app_ui.py (Self-Contained Conversational Clinical Lakehouse Web UI)
WHAT IT DOES:
  Provides a complete, standalone ChatGPT-style web interface where clinicians or
  analysts can ask ANY open-ended question in plain English. All custom theme
  colors, typography, and layout styling are embedded directly in this file.
================================================================================
"""

import pandas as pd
import streamlit as st
import sys
from pathlib import Path

# Lets this file import from the agent/ folder when run from anywhere
sys.path.append(str(Path(__file__).resolve().parents[1]))

# On Streamlit Community Cloud there is no `aws configure` login, so AWS keys come
# from the app's Secrets settings instead. Locally, with no secrets file, this is
# skipped and boto3 uses your normal AWS login. Must run before the agent import.
import os
try:
    for _key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION", "ATHENA_OUTPUT_LOCATION"):
        if _key in st.secrets:
            os.environ[_key] = str(st.secrets[_key])
except Exception:
    pass
from agent.text_to_sql_agent import generate_sql, run_athena_query, summarize_results

# 1. Page Configuration
st.set_page_config(
    page_title="FHIR Clinical Lakehouse AI",
    page_icon="🩺",
    layout="wide",
    initial_sidebar_state="expanded",
)

# 2. All-in-One Embedded Theme, Typography & Layout CSS (No config.toml needed)
st.markdown(
    """
    <style>
    @import url('https://googleapis.com');

    /* Global Font & App Background */
    html, body, [class*="css"], .stApp {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        background-color: #F8FAFC !important;
        color: #0F172A !important;
    }

    /* Main Content Padding */
    .block-container {
        padding-top: 2rem !important;
        padding-bottom: 3rem !important;
        max-width: 1050px;
    }

    /* Hero Header Banner */
    .hero-banner {
        background: linear-gradient(135deg, #0F766E 0%, #115E59 55%, #1E293B 100%);
        padding: 1.75rem 2rem;
        border-radius: 14px;
        color: #FFFFFF !important;
        margin-bottom: 1.5rem;
        box-shadow: 0 4px 14px rgba(15, 118, 110, 0.18);
    }
    .hero-banner h1 {
        margin: 0;
        font-size: 1.85rem;
        font-weight: 700;
        letter-spacing: -0.02em;
        color: #FFFFFF !important;
    }
    .hero-banner p {
        margin: 0.45rem 0 0 0;
        font-size: 0.98rem;
        color: #CCFBF1 !important;
        font-weight: 400;
    }

    /* Architecture Pill Badges */
    .badge-row {
        margin-top: 0.9rem;
        display: flex;
        flex-wrap: wrap;
        gap: 0.5rem;
    }
    .tech-badge {
        background-color: rgba(255, 255, 255, 0.14);
        border: 1px solid rgba(255, 255, 255, 0.25);
        color: #F0FDFA !important;
        padding: 0.22rem 0.65rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 500;
    }

    /* Sidebar Styling */
    section[data-testid="stSidebar"] {
        background-color: #FFFFFF !important;
        border-right: 1px solid #E2E8F0;
    }
    section[data-testid="stSidebar"] h3 {
        color: #0F766E !important;
        font-weight: 600;
    }

    /* Quick-Start & Action Buttons */
    .stButton > button {
        border-radius: 10px !important;
        border: 1px solid #CBD5E1 !important;
        background-color: #F8FAFC !important;
        color: #0F172A !important;
        text-align: left !important;
        font-size: 0.85rem !important;
        padding: 0.55rem 0.75rem !important;
        transition: all 0.15s ease-in-out !important;
    }
    .stButton > button:hover {
        border-color: #0F766E !important;
        background-color: #F0FDFA !important;
        color: #0F766E !important;
    }

    /* Chat Message Bubbles */
    div[data-testid="stChatMessage"] {
        background-color: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1rem 1.25rem;
        margin-bottom: 0.75rem;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
    }

    /* Bottom Chat Input Accent */
    div[data-testid="stChatInput"] textarea {
        border-radius: 12px !important;
        border: 1.5px solid #0F766E !important;
        background-color: #FFFFFF !important;
        color: #0F172A !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# 3. Render Top Hero Banner
st.markdown(
    """
    <div class="hero-banner">
        <h1>🩺 Clinical Data Lakehouse Assistant</h1>
        <p>Ask any clinical cohort, medication, or lab biomarker question in plain English — SQL runs automatically behind the scenes.</p>
        <div class="badge-row">
            <span class="tech-badge">⚡ Amazon Bedrock (Claude Sonnet 4.6)</span>
            <span class="tech-badge">🗄️ Amazon Athena + Glue Catalog</span>
            <span class="tech-badge">📦 Partitioned FHIR Parquet (S3)</span>
            <span class="tech-badge">🛡️ Read-Only Guardrails</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# 4. Sidebar: Dataset Scope, Optional Quick-Start Prompts & Controls
with st.sidebar:
    st.markdown("### 📊 Lakehouse Scope")
    st.info(
        "**Ask anything!** Type any custom question in the chat bar below.\n\n"
        "**Available Clinical Domains:**\n"
        "- Active chronic conditions & patient demographics (age, gender, city/state)\n"
        "- Standardized chronic prescriptions\n"
        "- Latest lab results & vitals (BMI, HbA1c, Blood Pressure, Glucose, Weight)"
    )

    st.markdown("### 💡 Quick-Start Ideas")
    st.caption("Click any example below or type your own question in the chat box:")
    starter_prompts = [
        "What are the top 5 chronic conditions and the average latest BMI for patients with each condition?",
        "What percentage of patients with essential hypertension are prescribed Lisinopril?",
        "How many patients have a latest Hemoglobin A1c above 6.5% without an active diabetes diagnosis?",
        "Which states have the highest number of patients with chronic conditions, and what is their average age?",
    ]
    for q in starter_prompts:
        if st.button(q, use_container_width=True):
            st.session_state["prefill_prompt"] = q

    st.divider()
    if st.button("🗑️ Clear Chat History", use_container_width=True):
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": "Chat cleared! Ask me any new question about our synthetic FHIR patient cohort.",
            }
        ]
        st.rerun()

# 5. Initialize Session Chat State
if "messages" not in st.session_state:
    st.session_state.messages = [
        {
            "role": "assistant",
            "content": (
                "Hello! I am your **Clinical Data Lakehouse Assistant**. "
                "Ask me any question in plain English about patient demographics, chronic conditions, "
                "prescribed medications, or latest lab biomarkers—I will query our FHIR lakehouse and summarize the findings."
            ),
        }
    ]

# 6. Render Conversation History
for msg in st.session_state.messages:
    avatar = "🩺" if msg["role"] == "assistant" else "🧑‍⚕️"
    with st.chat_message(msg["role"], avatar=avatar):
        st.markdown(msg["content"])

        # Optional Engineering Drawer (hidden by default so clinical users see only plain English)
        if "sql" in msg:
            with st.expander("🔍 Inspect Backend SQL, Query Telemetry & Raw Data"):
                m1, m2, m3 = st.columns(3)
                m1.metric("LLM SQL Gen", f"{msg.get('sql_gen_ms', 0)} ms")
                m2.metric("Athena Execution", f"{msg.get('athena_ms', 0)} ms")
                m3.metric("Parquet Scanned", f"{msg.get('kb_scanned', 0)} KB")

                st.code(msg["sql"], language="sql")
                if not msg["df"].empty:
                    st.dataframe(msg["df"], use_container_width=True)

# 7. Capture Open-Ended User Input (Typed in Chat Bar OR Clicked from Sidebar)
user_prompt = st.chat_input("Ask any clinical question in plain English (e.g., 'Average blood pressure for diabetic patients over 60')...")
if "prefill_prompt" in st.session_state:
    user_prompt = st.session_state.pop("prefill_prompt")

if user_prompt:
    # Display user message immediately
    st.session_state.messages.append({"role": "user", "content": user_prompt})
    with st.chat_message("user", avatar="🧑‍⚕️"):
        st.markdown(user_prompt)

    # Run Text-to-SQL -> Athena -> Plain-English Summary in the backend
    with st.chat_message("assistant", avatar="🩺"):
        with st.spinner("Translating question, querying Athena Parquet lakehouse, and summarizing..."):
            try:
                sql, sql_metrics = generate_sql(user_prompt)
                headers, data, athena_metrics = run_athena_query(sql)
                answer = summarize_results(user_prompt, headers, data)
                df = pd.DataFrame(data, columns=headers) if data else pd.DataFrame()

                sql_gen_ms = sql_metrics.get("sql_gen_ms", 0)
                athena_ms = athena_metrics.get("athena_ms", 0)
                kb_scanned = round(athena_metrics.get("bytes_scanned", 0) / 1024, 1)

                # Show clean plain-English answer first
                st.markdown(answer)

                # Keep SQL and telemetry neatly tucked inside an expandable drawer
                with st.expander("🔍 Inspect Backend SQL, Query Telemetry & Raw Data"):
                    m1, m2, m3 = st.columns(3)
                    m1.metric("LLM SQL Gen", f"{sql_gen_ms} ms")
                    m2.metric("Athena Execution", f"{athena_ms} ms")
                    m3.metric("Parquet Scanned", f"{kb_scanned} KB")

                    st.code(sql, language="sql")
                    if not df.empty:
                        st.dataframe(df, use_container_width=True)

                # Save full turn to session history
                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "content": answer,
                        "sql": sql,
                        "df": df,
                        "sql_gen_ms": sql_gen_ms,
                        "athena_ms": athena_ms,
                        "kb_scanned": kb_scanned,
                    }
                )

            except Exception as exc:
                st.error(f"⚠️ Query blocked or encountered an error: {exc}")