import os
import re
import time
from typing import Literal
from dotenv import load_dotenv
from google import genai
from google_play_scraper import Sort, reviews as gp_reviews
import pandas as pd
from pydantic import BaseModel, Field
import streamlit as st

load_dotenv()

st.set_page_config(
    page_title="Q-Commerce VoC Co-Pilot",
    page_icon="📊",
    layout="wide",
)

# Subtle custom CSS for clean PM badges and spacing
st.markdown(
    """
    <style>
    .badge {
        display: inline-block;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        margin-right: 6px;
    }
    .team-product { background-color: #DBEAFE; color: #1E40AF; }
    .team-ops { background-color: #FEF3C7; color: #92400E; }
    .team-support { background-color: #FCE7F3; color: #9D174D; }
    .sev-critical { background-color: #FEE2E2; color: #991B1B; }
    .sev-high { background-color: #FFEDD5; color: #9A3412; }
    .sev-medium { background-color: #F3F4F6; color: #374151; }
    </style>
    """,
    unsafe_allow_html=True,
)

MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]

PRESET_APPS = {
    "Zepto": "com.zeptoconsumerapp",
    "Blinkit": "com.grofers.customerapp",
    "Swiggy (Instamart)": "in.swiggy.android",
    "BigBasket": "com.bigbasket.mobileapp",
    "Custom App ID...": "",
}


# --- Strict Output Schema ---
class PainPoint(BaseModel):
  theme: str = Field(description="Concise pain point name")
  owner_team: Literal["Product/UX", "Supply Chain/Ops", "Customer Support"]
  severity: Literal["Critical", "High", "Medium"]
  review_ids: list[str] = Field(description="Exact review_ids from the input")
  verbatim_quotes: list[str] = Field(
      description="2-3 exact short quotes copied verbatim from those reviews"
  )
  churn_signals_count: int = Field(
      description="Count of reviews mentioning uninstalling, deleting, or switching"
  )
  roadmap_recommendation: str = Field(
      description="Specific, actionable fix for the owning team"
  )


class VoCReport(BaseModel):
  executive_summary: str = Field(
      description="2-sentence summary of the biggest retention threat"
  )
  pain_points: list[PainPoint] = Field(
      description="Top 5 pain points ranked by frequency and churn impact"
  )


# --- Helpers ---
def get_api_key() -> str:
  key = os.getenv("GEMINI_API_KEY", "")
  if not key:
    try:
      key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
      pass
  return key


def scrub_pii(text: str) -> str:
  text = str(text)
  text = re.sub(r"\b\d{10}\b", "[REDACTED_PHONE]", text)
  text = re.sub(
      r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
      "[REDACTED_EMAIL]",
      text,
  )
  return text.strip()


def prepare_dataframe(df: pd.DataFrame) -> pd.DataFrame:
  df = df.copy()
  text_col = next(
      (c for c in df.columns if c.lower() in ["text", "review", "content", "feedback"]),
      df.columns[0],
  )
  df["text"] = df[text_col].astype(str).apply(scrub_pii)
  if "review_id" not in df.columns:
    df["review_id"] = [f"R{i+1:03d}" for i in range(len(df))]
  if "rating" not in df.columns:
    df["rating"] = "N/A"
  return df[["review_id", "rating", "text"]]


@st.cache_data(show_spinner=False, ttl=1800)
def fetch_live_reviews(app_id: str, target_count: int, max_rating: int) -> pd.DataFrame:
  result, _ = gp_reviews(
      app_id.strip(),
      lang="en",
      country="in",
      sort=Sort.NEWEST,
      count=min(target_count * 4, 600),
  )
  cleaned = []
  for r in result:
    text = r.get("content", "") or ""
    score = r.get("score", 5)
    if score <= max_rating and len(text.split()) >= 6:
      cleaned.append({
          "review_id": f"R{len(cleaned) + 1:03d}",
          "rating": score,
          "text": scrub_pii(text),
      })
    if len(cleaned) >= target_count:
      break
  return pd.DataFrame(cleaned)


def analyze_reviews(df_batch: pd.DataFrame, api_key: str) -> tuple[VoCReport, str]:
  client = genai.Client(api_key=api_key)
  reviews_block = "\n".join(
      f"[{row.review_id}] ({row.rating}★): {row.text}"
      for row in df_batch.itertuples()
  )

  prompt = f"""
You are a Senior Product Manager at a Quick-Commerce / Consumer Tech company.
Analyze these {len(df_batch)} customer reviews and extract the top 5 actionable pain points.

Rules:
1. Classify each pain point into Product/UX (app bugs, checkout UI, fee transparency), Supply Chain/Ops (dark-store stockouts, damaged produce, rider ETA misses), or Customer Support (refund friction, bot loops).
2. Cite ONLY exact review_ids present in the input (e.g., R004, R019). Never invent IDs or quotes.
3. Count explicit churn signals (e.g., "uninstalling", "switching to Blinkit/Instamart", "never ordering again").
4. Make roadmap recommendations concrete—never write vague advice like "improve delivery".

Reviews:
{reviews_block}
"""

  last_error = None
  for model_id in MODELS:
    for attempt in range(2):
      try:
        response = client.models.generate_content(
            model=model_id,
            contents=prompt,
            config={
                "response_mime_type": "application/json",
                "response_json_schema": VoCReport.model_json_schema(),
            },
        )
        return VoCReport.model_validate_json(response.text), model_id
      except Exception as e:
        last_error = e
        if "503" in str(e) or "UNAVAILABLE" in str(e) or "429" in str(e):
          time.sleep(2 * (attempt + 1))
          continue
        raise e
  raise RuntimeError(f"All models busy. Last error: {last_error}")


# --- Header ---
st.title("Q-Commerce Voice of Customer Co-Pilot")
st.caption(
    "Evidence-backed Product vs. Supply Chain/Ops triage. "
    "All data is processed strictly in-memory with automated PII redaction."
)

api_key = get_api_key()
if not api_key:
  st.error("GEMINI_API_KEY not found. Add it to your local .env file or Streamlit Secrets.")
  st.stop()

if "active_df" not in st.session_state:
  st.session_state.active_df = None
  st.session_state.source_label = ""

# --- Dual Input Tabs ---
tab_live, tab_csv = st.tabs(["Live Play Store (App ID)", "Upload CSV / Sample Data"])

with tab_live:
  col1, col2, col3, col4 = st.columns([1.3, 1.8, 1, 1])
  with col1:
    preset = st.selectbox("Quick Preset", list(PRESET_APPS.keys()))
  with col2:
    app_id = st.text_input(
        "Google Play App ID",
        value=PRESET_APPS[preset],
        placeholder="e.g. com.zeptoconsumerapp",
    )
  with col3:
    live_count = st.slider("Reviews to pull", 20, 150, 50, 10, key="live_slider")
  with col4:
    max_stars = st.selectbox("Max Rating", [3, 2, 1, 5], index=0, help="3 = focus on 1–3★ pain points")

  if st.button("Fetch Live Reviews", use_container_width=True):
    if not app_id.strip():
      st.warning("Enter a valid Google Play App ID (from the Play Store URL `?id=...`).")
    else:
      with st.spinner(f"Fetching latest {live_count} reviews for {app_id}..."):
        try:
          fetched = fetch_live_reviews(app_id, live_count, max_stars)
          if fetched.empty:
            st.warning("No matching reviews found. Try increasing Max Rating or checking the App ID.")
          else:
            st.session_state.active_df = fetched
            st.session_state.source_label = f"Live Play Store: {app_id} ({len(fetched)} reviews)"
            st.success(f"Loaded {len(fetched)} PII-redacted reviews from `{app_id}`.")
        except Exception as e:
          st.error(f"Could not fetch reviews for `{app_id}`: {e}")

with tab_csv:
  c1, c2 = st.columns([2, 1])
  with c1:
    uploaded_file = st.file_uploader(
        "Upload reviews CSV (needs a 'text' or 'review' column)",
        type=["csv"],
    )
    if uploaded_file is not None:
      csv_df = prepare_dataframe(pd.read_csv(uploaded_file))
      st.session_state.active_df = csv_df
      st.session_state.source_label = f"Uploaded CSV: {uploaded_file.name}"
  with c2:
    st.write("")
    st.write("")
    if st.button("Load 150 Sample Zepto Reviews", use_container_width=True):
      if os.path.exists("zepto_reviews.csv"):
        st.session_state.active_df = prepare_dataframe(pd.read_csv("zepto_reviews.csv"))
        st.session_state.source_label = "Sample Dataset: 150 Public Zepto Reviews"
        st.success("Loaded sample dataset.")
      else:
        st.error("zepto_reviews.csv not found.")

# --- Analysis & Dashboard ---
df = st.session_state.active_df
if df is not None and not df.empty:
  st.divider()
  max_avail = len(df)
  analyze_n = st.slider(
      f"Reviews to analyze ({st.session_state.source_label})",
      min_value=min(10, max_avail),
      max_value=min(150, max_avail),
      value=min(50, max_avail),
      step=10,
  )
  batch = df.head(analyze_n)

  if st.button(f"Run VoC Analysis on {len(batch)} Reviews", type="primary", use_container_width=True):
    with st.spinner(f"Analyzing {len(batch)} reviews with citation guardrails..."):
      try:
        report, used_model = analyze_reviews(batch, api_key)
      except Exception as e:
        st.error(f"Analysis failed: {e}. Please try again in a few seconds.")
        st.stop()

    valid_ids = set(batch["review_id"])
    total_cited = sum(len(p.review_ids) for p in report.pain_points)
    total_verified = sum(
        len([rid for rid in p.review_ids if rid in valid_ids])
        for p in report.pain_points
    )
    accuracy = (total_verified / total_cited * 100) if total_cited else 0.0
    total_churn = sum(p.churn_signals_count for p in report.pain_points)

    # KPI Row
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Reviews Analyzed", len(batch))
    k2.metric("Citation Accuracy", f"{accuracy:.1f}%", f"{total_verified}/{total_cited} verified")
    k3.metric("Churn Signals", total_churn)
    k4.metric("Model Used", used_model)

    st.info(f"**Executive Summary:** {report.executive_summary}")

    # Pain Point Cards
    team_css = {
        "Product/UX": "team-product",
        "Supply Chain/Ops": "team-ops",
        "Customer Support": "team-support",
    }
    sev_css = {
        "Critical": "sev-critical",
        "High": "sev-high",
        "Medium": "sev-medium",
    }

    for i, p in enumerate(report.pain_points, 1):
      verified_ids = [rid for rid in p.review_ids if rid in valid_ids]
      fake_ids = [rid for rid in p.review_ids if rid not in valid_ids]
      conf_label = "Low Confidence (<3)" if len(verified_ids) < 3 else "High Confidence"

      with st.container(border=True):
        st.markdown(f"#### {i}. {p.theme}")
        st.markdown(
            f"<span class='badge {team_css[p.owner_team]}'>{p.owner_team}</span>"
            f"<span class='badge {sev_css[p.severity]}'>{p.severity}</span>"
            f"<span class='badge sev-medium'>{len(verified_ids)} Verified Reviews</span>"
            f"<span class='badge sev-medium'>{p.churn_signals_count} Churn Signals</span>"
            f"<span class='badge sev-medium'>{conf_label}</span>",
            unsafe_allow_html=True,
        )
        st.markdown(f"**Roadmap Action:** {p.roadmap_recommendation}")

        if fake_ids:
          st.warning(f"Guardrail blocked {len(fake_ids)} unverified citation(s): {fake_ids}")

        with st.expander(f"View Source Quotes & IDs ({', '.join(verified_ids[:6])})"):
          for q in p.verbatim_quotes:
            st.markdown(f'> "{q}"')

  with st.expander(f"Preview Loaded Data ({len(batch)} rows — PII redacted)"):
    st.dataframe(batch, use_container_width=True, hide_index=True)

st.divider()
st.caption(
    "Independent portfolio project built using publicly available Google Play Store reviews. "
    "Not affiliated with or endorsed by any listed brand."
)
