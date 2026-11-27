# Q-Commerce Voice of Customer (VoC) 

**Live Demo:** [Launch App](https://qcommerce-voc.streamlit.app/) | **AI Eval Sheet:** [View Evals](https://docs.google.com/spreadsheets/d/e/2PACX-1vSaSArF8-p9Tf15pIOinnVs_MKBuUBtB76EzVYa28FLFCFZ2McRue8GgfoIuuq3uxHYFCLjTtj4YdFp/pubhtml?gid=53405325&single=true)|**PRD:**[View PRD](https://docs.google.com/presentation/d/1d4dEBQ3Y6ArQCEBsS8xPnKM9QMWJeZQ2ppk8mmh5kF8/edit?usp=sharing)

An evidence-backed AI triage engine for Quick-Commerce Product Managers. It converts live Google Play Store reviews (via App ID) or custom CSV exports into prioritized **Product/UX**, **Supply Chain/Ops**, and **Customer Support** roadmap decisions—complete with deterministic citation verification and automated PII redaction.

---

## 1. Real User Problem
Quick-Commerce PMs receive thousands of unstructured 1–3★ Play Store reviews and support tickets every week. Manually tagging them in spreadsheets takes 2–3 hours per cycle, and generic LLM summarizers fail in real PM workflows because they:
1. Produce vague themes (*"users are unhappy with delivery"*) with no verifiable source.
2. Blur **Product/UX bugs** (hidden checkout fees, UPI freezes) with **Supply Chain/Ops failures** (dark-store stockouts, damaged produce, rider ETA misses).
3. Hallucinate counts or miss Hinglish complaints and explicit churn signals.

---

## 2. AI Workflow & System Architecture
1. **Ingestion & Signal Filtering:** Pulls live Play Store reviews via App ID (defaulting to `max_rating <= 3` and `>= 6 words` to strip 5★ noise) or accepts in-memory CSV uploads.
2. **Privacy Layer (Pre-LLM):** Deterministic regex scrubs 10-digit phone numbers (`[REDACTED_PHONE]`) and email addresses (`[REDACTED_EMAIL]`) before any text leaves the server. Nothing is written to disk.
3. **Structured Extraction:** `gemini-3.8-flash` (with automatic retry and fallback to `gemini-3.5-flash-lite` on `503`/`429` spikes) outputs strict Pydantic-validated JSON containing theme, owning team, severity, exact `review_ids`, verbatim quotes, churn signal count, and a concrete roadmap action.
4. **Deterministic Verification (Post-LLM):** Python cross-checks every cited `review_id` against the input batch, blocks unverified IDs, calculates **Citation Accuracy %**, and flags themes with `<3` verified reviews as `Low Confidence`.
5. **Human-in-the-Loop Audit:** PMs inspect the ranked cards and expand the **View Source Quotes** drawer to verify any insight in one click.

---

## 3. Evals, Failure Modes & Guardrails

Stress-tested on a 12-case Q-Commerce edge-case suite (`voc_eval_sheet.csv`) covering Hinglish, sarcastic 5★ reviews, multi-issue complaints, PII leaks, and positive controls.

| Failure Mode | Real-World Risk | Guardrail / Fallback Implemented |
| :--- | :--- | :--- |
| **Hallucinated Citations** | PM pitches a roadmap item backed by non-existent reviews. | Strict `review_id` whitelist check in Python; unverified IDs are stripped and surfaced as a warning. |
| **PII Leakage** | Customer phone numbers/emails sent to third-party LLM APIs. | Pre-LLM regex redaction + strictly in-memory processing (zero database storage). |
| **API Demand Spikes (`503`)** | Live demo crashes during a stakeholder review. | Exponential backoff retry + automatic fallback from `gemini-3.8-flash` to `gemini-3.5-flash-lite`. |
| **Low-Sample Noise** | A single angry review gets prioritized as a major theme. | Auto-tags any cluster with `<3` verified reviews as `Low Confidence`. |

---

## 4. Target Product & Business Metrics
* **Primary User Metric (Efficiency):** Reduce weekly VoC triage time from **~2 hours** of manual spreadsheet tagging to **<3 minutes**.
* **AI Trust Metric (Quality):** Maintain **>=95% Citation Accuracy** and **100% PII Redaction** across all batches.
* **Downstream Business Metric (Retention):** % of flagged churn-driving themes translated into sprint tickets within 14 days.

---

## 5. User Testing & Iteration Log
*(Update this section after 2–3 peers/PMs test your live link)*
* **Testers:** [e.g., 3 Product & Ops peers]
* **What worked:** Separation of Product/UX vs. Supply Chain/Ops ownership and one-click quote verification.
* **What broke / feedback:** Initially required manual CSV uploads and hit a `503` spike during testing.
* **Fixes shipped:** Added live Google Play App ID scraping with Q-Commerce presets, plus automatic model fallback.

### Why Not Just Use ChatGPT or existing Chatbots?

ChatGPT is a general-purpose text generator; this tool is a repeatable, auditable triage pipeline with privacy, schema, and citation guardrails built in.

| Failure Point | Raw ChatGPT | Q-Commerce VoC Co-Pilot |
| :--- | :--- | :--- |
| **Hallucinated Evidence** | Invents vague counts (*"many users hate delivery"*) or paraphrases fake quotes with no verifiable source. | **Deterministic Verification:** Cross-checks every `review_id` against the input dataset in Python, blocks fabricated IDs, and surfaces a live **Citation Accuracy %**. |
| **Data Privacy & PII** | Pasting raw review or support exports exposes customer phone numbers and emails to a third-party chat interface. | **Pre-LLM Guardrail:** Regex scrubs 10-digit phone numbers and emails in-memory *before* any text hits the API; zero data is written to disk. |
| **Manual Friction** | Requires manual scraping, filtering out 5★ noise, prompt engineering, and reformatting every week. | **End-to-End Pipeline:** Enter any Google Play App ID → auto-fetches live reviews → filters out 4–5★ noise → outputs standardized roadmap cards in seconds. |
| **Inconsistent Taxonomy** | Shifts category names across runs (*"Logistics"*, *"Delivery"*, *"Shipping"*), breaking week-over-week tracking. | **Strict Pydantic Schema:** Locks ownership to `Product/UX`, `Supply Chain/Ops`, or `Customer Support` on every run. |

---
*Disclaimer: Independent portfolio project built using publicly available Google Play Store reviews. Not affiliated with or endorsed by any listed brand.*
