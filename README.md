# SafeStay: LLM-Assisted Trip Planner for Chicago

CS 4371 Group Project 2, Group 55 (Chicago): Dev Nair and Denilson Montalvo.

SafeStay combines Chicago police incident reports (processed with Spark), live hotel
prices (Xotelo), places to visit (OpenStreetMap), historical temperatures and an LLM
(openai/gpt-oss-120b on Groq) behind a Streamlit web app. The application grounds its answers in processed data and API responses, then checks numerical claims before displaying them. This check reduces unsupported numbers but does not guarantee that every statement is factually correct.

## Requirements

- Python 3.10 or newer (tested on 3.10 and 3.13)
- Java 11 or 17 and PySpark 3.5.8 (only to re-run the Spark steps of Task 1), or the course Docker image `cs4371-spark-full:3.5.8` (tested with Java 11)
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
(the web app uses `python-dotenv`; the Docker commands below pass the file explicitly). Standalone scripts also need these variables in their process environment when run natively.

| Variable | Used by |
|---|---|
| `GROQ_API_KEY` | Tasks 2, 3, 5, 8 (main LLM) |
| `GEMINI_API_KEY` | Task 3 (second model) |
| `SOCRATA_APP_TOKEN` | Task 1 download, community-area boundaries |

## Run

**Run every command from this folder** (the API cache is the relative folder `cache/`). The supplied aggregate data and task outputs allow the app to run without rebuilding Task 1. Restore the submission cache and `data/provided/` before the demo. Running task scripts again may overwrite their saved outputs; retain a copy of the submitted results.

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
| 1 | See the ordered Task 1 commands below | `neighbourhood_month.parquet`, `neighbourhood_month.csv`, `t1_summary.txt`, `t1_cleaning_counts.json`, `t1_category_mapping.json` |
| 2 | `python src/task2_outlook.py`, then `python src/task2_summary.py` | `t2_outlook_<month>.csv`, `t2_all_areas_<month>.csv`, `t2_summary_<month>.md` |
| 3 | `python src/task3_comparison.py` | `t3_llm_answers.json`, `t3_comparison.csv`, `t3_metrics.txt` |
| 4 | `python src/task4_hotels.py` | `t4_hotels.csv`, `t4_nearby.csv` |
| 5 | `streamlit run app.py` (optional CLI: `python src/task5_answer.py`) | `t5_transcripts.md` |
| 6 | `python src/task6_best_months.py` | `t6_best_months.csv` |
| 7 | `python src/task7_evaluation.py` (uses existing `t7_test_cases.json`) | `t7_evaluation.csv`, `t7_metrics.txt`, `t7_test_cases.json` |
| 8 | `python src/task8_attractions.py` | `t8_attractions_<month>.csv`, `t8_neighbourhoods_<month>.csv`, `t8_summary_<month>.md` |

### Task 1 — Rebuild the incident dataset (optional for the demo)

Run these in order, using PySpark 3.5.8 and a compatible Java installation, or the Docker commands below. The download uses the Socrata token; geographic validation retrieves Chicago community-area boundaries. Intermediate files are written under `data/raw/`, which is deliberately excluded from the submission.

```bash
python src/download_incidents.py
spark-submit src/raw_to_parquet.py
spark-submit src/clean_incidents.py
spark-submit src/validate_locations.py
spark-submit src/classify_incidents.py
spark-submit src/aggregate_incidents.py
```

The verified pipeline collected 764,137 records and retained 751,064 after cleaning and geographic validation. Its aggregate contains 2,772 rows (77 community areas × 36 months). The boundary lookup is stored in `data/provided/community_areas.csv` and `data/provided/community_areas.geojson`.

### Tasks 2, 3, 6 and 7 — Reproduction notes

- Task 2 produces the July and December outlooks and grounded summaries. The reusable outlook function accepts months 1–12.
- Task 3 runs GPT-OSS-120B and `gemini-3.8-flash` under grounded and ungrounded conditions (temperature 0). Model access and free-tier limits may change; the saved results are provided.
- Task 6 reads `data/provided/city_temperature.csv` (2020–2024) and the aggregated incident CSV (2022–2024). It ranks all 12 months using equal weights for temperature-distance rank and incident-volume rank.
- Task 7 uses 20 pre-labeled requests and calls the same `handle_message` function used by the app through `task7_adapter.py`. `python src/task7_test_cases.py` recreates the original test set; do not regenerate or modify labels to evaluate the existing results. Hotel and attraction tests may take several minutes and require live services for uncached requests. Relative dates and prices can change between runs.

### Docker execution (Windows PowerShell)

The course image `cs4371-spark-full:3.5.8` was used to test the incident pipeline and Tasks 2, 3, 6 and 7. Start Docker Desktop and run from the project root. Replace the example script name with the desired script.

Spark example:

```powershell
docker run --rm --env-file .env --mount "type=bind,source=$($PWD.Path),target=/workspace" -w /workspace --entrypoint /opt/spark/bin/spark-submit cs4371-spark-full:3.5.8 src/aggregate_incidents.py
```

Ordinary Python example:

```powershell
docker run --rm --env-file .env --mount "type=bind,source=$($PWD.Path),target=/workspace" -w /workspace --entrypoint python3 cs4371-spark-full:3.5.8 src/task7_evaluation.py
```

For the web app, use the native installation above. If using the course image, install the web dependencies in the container and expose port 8501 (the following is an alternative launch command, not the environment used for the verified command-line evaluation):

```powershell
docker run --rm --env-file .env -p 8501:8501 --mount "type=bind,source=$($PWD.Path),target=/workspace" -w /workspace --entrypoint /bin/bash cs4371-spark-full:3.5.8 -lc "python3 -m pip install -r requirements.txt && python3 -m streamlit run app.py --server.address=0.0.0.0"
```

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
| `src/download_incidents.py` | Paginated Socrata incident collection |
| `src/raw_to_parquet.py` | Spark conversion from JSONL to Parquet |
| `src/clean_incidents.py`, `src/validate_locations.py` | Spark cleaning and geographic validation |
| `src/classify_incidents.py`, `src/aggregate_incidents.py` | Offense classification and monthly aggregation |
| `src/llm_utils.py` | Groq requests and strict numeric validation for Task 2; shared Groq call for Task 3 |
| `src/task2_outlook.py`, `src/task2_summary.py` | Monthly neighbourhood outlook and grounded summaries |
| `src/task3_comparison.py` | Grounded and ungrounded model comparison |
| `src/task6_best_months.py` | Temperature and incident-based month ranking |
| `src/task7_test_cases.py`, `src/task7_adapter.py`, `src/task7_evaluation.py` | Labeled requests, assistant interface adapter and integrated evaluation |
| `src/task4_hotels.py` | Xotelo hotel list and prices, cheapest options, nearby alternatives |
| `src/task5_assistant.py` | LLM call 1: request to JSON, validation, ask / decline / answer |
| `src/task5_answer.py` | Runs Tasks 2, 4, 6 and 8 for a request; LLM call 2 writes the answer; number check |
| `src/task8_attractions.py` | Overpass attractions, context, scoring, neighbourhood ranking, summary |
| `app.py` | Streamlit web app |

## Cache and service outages

`cache/` holds API responses (incident pages, hotels, attractions, LLM and boundaries) with their retrieval times. If Xotelo or Overpass is down, the app uses available cached responses and labels their age. Uncached requests may still require live services. The combined cache measured 186.32 MB (177.69 MiB) after the Task 7 evaluation and should be included in the private submission ZIP; if it grows beyond the assignment's 200 MB limit, supply an accessible cache link instead. The public repository need not contain the full cache.

## Verified evaluation snapshot

The integrated Task 7 run on December 5, 2026 evaluated 20 requests: 85% field extraction accuracy, 10% strict exact JSON match, 90% action accuracy, 66.67% follow-up action accuracy and 100% decline accuracy. All 13 generated answers passed the numerical check. Average response time was 37.46 seconds, with 145 live API calls in total and zero execution errors. Preference representation and implicit city handling explain many extraction mismatches; optional hotel fields explain two action mismatches. Numerical validation is not semantic fact-checking. See `outputs/t7_evaluation.csv` and `outputs/t7_metrics.txt` for the full recorded run.

## Submission and demo

The private submission ZIP contains the source, README, requirements, empty `.env.example`, all task outputs, supporting data, cache (or a link as required), report PDF and both members' full AI-use transcript PDFs under `ai_transcripts/`. Do not include `.env`, API credentials, `data/raw/`, virtual environments or Python bytecode. Before the demo, restore the cache and personal API keys in a fresh copy and verify the submitted app.

## Data credits and terms

- Incidents and boundaries: City of Chicago Data Portal (Socrata).
- Hotel prices: Xotelo (free API). SafeStay compares prices; it does not book.
- Places: © OpenStreetMap contributors, ODbL, via the Overpass API.
- Temperatures: `city_temperature.csv` from Homework 2/4.
- LLMs: Groq GPT-OSS-120B and Google Gemini Flash (Task 3 comparison).

Historical reported incident counts are not measures of individual visitor safety. Hotel prices are snapshots, not guaranteed availability or final charges. The application is a planning tool, not a booking service.

