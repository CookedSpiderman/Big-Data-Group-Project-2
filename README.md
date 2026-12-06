# SafeStay: LLM-Assisted Trip Planner for Chicago

CS 4371 Group Project 2, Group 55 (Chicago): Dev Nair and Denilson Montalvo.

SafeStay combines Chicago police incident reports (processed with Spark), live hotel
prices (Xotelo), places to visit (OpenStreetMap), historical temperatures and an LLM
(openai/gpt-oss-120b on Groq) behind a Streamlit web app. Every number shown comes
from our processed data or an API response; the LLM only reads and explains them.

## Requirements

- Python 3.10 or newer (tested on 3.10 and 3.13)
- Java 17 (only to re-run the Spark steps of Task 1)
- Free accounts: Groq (API key), Google AI Studio (Gemini key, Task 3 only),
  City of Chicago data portal (Socrata app token, Task 1 only)

## Install

From the folder that contains this README:

```bash
python -m venv .venv
# Windows PowerShell:  .\.venv\Scripts\Activate.ps1
# macOS / Linux:       source .venv/bin/activate
pip install -r requirements.txt
```

## Environment variables

Copy `.env.example` to `.env` and fill in the values. `.env` is git-ignored and
must never be committed. The code reads keys from environment variables only
(`python-dotenv` loads `.env` into the environment).

| Variable | Used by |
|---|---|
| `GROQ_API_KEY` | Tasks 2, 3, 5, 8 (main LLM) |
| `GEMINI_API_KEY` | Task 3 (second model) |
| `SOCRATA_APP_TOKEN` | Task 1 download, community-area boundaries |

## Run

**Run every command from this folder** (the API cache is the relative folder `cache/`).

### Web app (Task 5, used in the demo)

```bash
streamlit run app.py
```

Opens at http://localhost:8501 with four tabs:

- **Assistant**: chat. Asks follow-up questions when details are missing and
  declines other cities or topics. *New conversation* resets the chat; *Save
  transcript* appends the conversation to `outputs/t5_transcripts.md`.
- **Hotels**: Task 4 search. Tick *Live search* to force live Xotelo calls;
  untick it to answer from the cache. Pick a hotel to see others within 2 km.
- **Map**: Task 8. Pick a month and budget; hotels (blue), attractions (orange)
  and the top 10 places (red), with the top-10 places and top-5 neighbourhoods.
- **Incidents & months**: Task 2 outlook for any month, Task 6 best months,
  Task 3 LLM comparison.

### Tasks from the command line

| Task | Command | Outputs (in `outputs/`) |
|---|---|---|
| 1 | `python src/download_incidents.py`, `python src/raw_to_parquet.py`, `python src/clean_incidents.py`, `python src/validate_locations.py` (see Dev's notes below) | `neighbourhood_month.parquet`, `t1_summary.txt` |
| 2 | `python src/task2_outlook.py` | `t2_outlook_<month>.csv`, `t2_summary_<month>.md` |
| 3 | *(Dev to fill in)* | `t3_llm_answers.json`, `t3_comparison.csv`, `t3_metrics.txt` |
| 4 | `python src/task4_hotels.py` | `t4_hotels.csv`, `t4_nearby.csv` |
| 5 | `streamlit run app.py` (optional CLI: `python src/task5_answer.py`) | `t5_transcripts.md` |
| 6 | *(Dev to fill in)* | `t6_best_months.csv` |
| 7 | *(Dev to fill in)* | `t7_evaluation.csv` |
| 8 | `python src/task8_attractions.py` | `t8_attractions_<month>.csv`, `t8_neighbourhoods_<month>.csv`, `t8_summary_<month>.md` |

Task 4 options:

```bash
python src/task4_hotels.py --check-in 2027-03-12 --nights 2 --guests 2 --budget 150
python src/task4_hotels.py --check-in 2027-01-15 --nights 3 --n-hotels 20 --refresh   # live
python src/task4_hotels.py --nearby "Hilton Chicago" "The Drake"
```

Task 8 options: `--months 7 12`, `--budget 200`, `--refresh`, `--no-summary`.

## Code layout

| File | Purpose |
|---|---|
| `src/cache_utils.py` | `cached_request`: caches every API response with its retrieval time, waits 1.1 s between live calls, falls back to the cache when an API is down |
| `src/geo_utils.py` | Ray-casting point-in-polygon (community area of a point) and haversine distance |
| `src/llm_client.py` | Groq call (temperature 0), JSON parsing, the number check, grounded summaries, API-call counting |
| `src/task2_outlook.py` | Monthly neighbourhood outlook |
| `src/task4_hotels.py` | Xotelo hotel list and prices, cheapest options, nearby alternatives |
| `src/task5_assistant.py` | LLM call 1: request to JSON, validation, ask / decline / answer |
| `src/task5_answer.py` | Runs Tasks 2, 4, 6 and 8 for a request; LLM call 2 writes the answer; number check |
| `src/task8_attractions.py` | Overpass attractions, context, scoring, neighbourhood ranking, summary |
| `app.py` | Streamlit web app |

## Cache and service outages

`cache/` holds every API response (hotels, attractions, LLM, boundaries) with its
retrieval time. If Xotelo or Overpass is down, the app says so and uses cached
results labelled with their age. The cache is included in the submission so the
app can run without live services.

## Data credits and terms

- Incidents and boundaries: City of Chicago Data Portal (Socrata).
- Hotel prices: Xotelo (free API). SafeStay compares prices; it does not book.
- Places: © OpenStreetMap contributors, ODbL, via the Overpass API.
- Temperatures: `city_temperature.csv` from Homework 2/4.
