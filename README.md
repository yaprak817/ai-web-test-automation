# AI Web Test Automation

AI-powered web discovery and automated software testing with local LLM integration, self-healing locators, Docker deployment, and evidence-based reporting.

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![Playwright](https://img.shields.io/badge/Playwright-Python-2EAD33?logo=playwright&logoColor=white)](https://playwright.dev/python/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![SQLite](https://img.shields.io/badge/Storage-SQLite-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)

**Language:** English | [Türkçe](README_TR.md)

## Project Overview

This project discovers pages and visible UI structures on authorized websites, builds an evidence-linked site map, generates test scenarios, and runs a bounded sample of safe browser checks. The SiteScope dashboard presents discovery results, test states, root-cause evidence, AI suggestions, and HTML/JSON/CSV exports.

The standard mode uses deterministic rules and does not need an AI key or model. Optional modes add local Ollama inference or OpenAI commentary without allowing an LLM to change deterministic test outcomes.

## Problem Statement

Traditional UI automation often starts with hand-written selectors and undocumented assumptions about what a site should do. That approach is brittle on unfamiliar websites and can report unknown behavior as a pass. This project starts from rendered page evidence, keeps observations distinct from inferences, and marks tests that lack a safe, verifiable expected result as blocked or not run.

## Key Features

- Same-origin page discovery with page/depth limits and a low request rate.
- URL and destination checks that reject private, loopback, link-local, and reserved IP addresses.
- Page validation that distinguishes ready content, access blocks, site errors, insufficient evidence, and browser automation errors.
- DOM and accessibility snapshots linked to discovered modules and generated scenarios.
- Rule-based analysis plus optional local Qwen3 1.7B or OpenAI analysis.
- Self-healing locator retries using unique, evidence-backed alternatives; ambiguous matches remain for manual review.
- Per-test states including PASS, FAIL, BLOCKED, SKIP, ERROR, and NOT_RUN.
- Persistent run history and HTML, JSON, and CSV report exports.
- A bundled local demo and controlled HTTP 202/redirect fixtures for safe regression checks.
- Docker Compose deployment with a non-root, read-only application container and persistent state under `/data`.

## System Architecture

```mermaid
flowchart LR
    U[Dashboard] --> API[FastAPI API and bounded job queue]
    API --> C[Playwright Chromium crawler]
    C --> V[URL, origin and page validation]
    V --> S[DOM and accessibility snapshots]
    S --> D[Evidence-based discovery]
    D --> R[Deterministic rule analysis]
    R --> G[Test scenario generation]
    G --> T[Isolated browser test runner]
    T --> H[Self-healing locator retry]
    R -. optional summaries .-> L[Local Ollama Qwen3]
    R -. optional summaries .-> O[OpenAI commentary]
    T --> Q[Report and root-cause builder]
    L -. validated suggestions .-> Q
    O -. validated suggestions .-> Q
    Q --> DB[(SQLite and JSON under /data)]
    Q --> X[Dashboard and HTML / JSON / CSV exports]
```

The crawler stays on the supplied origin, while page validation decides whether test generation and interaction are safe. AI output is schema-checked and evidence-linked; it cannot execute browser actions or change test statuses.

## Technology Stack

| Area | Technology |
| --- | --- |
| API and application | Python 3.12, FastAPI, Uvicorn |
| Browser automation | Playwright Python 1.64.1 and its matching headless Chromium shell |
| State and reports | SQLite, JSON, HTML, CSV |
| Local AI | Ollama with Qwen3 1.7B (optional) |
| Cloud AI | OpenAI API (optional, requires a user-provided key) |
| Runtime and tests | Docker Compose, pytest |

## Project Structure

```text
ai_engine/       Rule-based analysis and optional LLM adapters
app/             FastAPI routes, configuration, and application logging
browser/         URL safety, snapshots, and page validation
database/        SQLite persistence and run history
discovery/       Same-origin crawler and module discovery
documentation/   Architecture, validation notes, benchmark evidence, screenshots
experiments/     Reproducible analysis-mode comparisons over stored observations
frontend/        Dashboard and bundled local demo
ops/             Ollama startup and scoped local-AI cleanup helpers
reporting/       Report creation, persistence, and HTML/JSON/CSV exports
self_healing/    Evidence-based locator alternatives
test_generator/  Evidence-linked scenario generation
test_runner/     Isolated browser test execution and outcome classification
tests/           Unit, regression, safety, and opt-in Compose E2E tests
```

## Installation and Quick Start

Requirements: Docker Desktop or Docker Engine with Docker Compose v2. The project does not require a host Python or Anaconda environment.

```powershell
git clone https://github.com/yaprak817/ai-web-test-automation.git
Set-Location ai-web-test-automation
Copy-Item .env.example .env
docker compose up --build -d
docker compose ps
```

Open <http://localhost:8001>. The default rule-based mode needs no API key and no model download. The `.env` file is local configuration and is ignored by Git. Keep API keys there; never commit them.

## Docker Deployment

The app binds to `127.0.0.1:8001` by default. Docker Compose stores SQLite history, reports, logs, and run screenshots in the `app_data` named volume mounted at `/data`. `docker compose down` stops the services and keeps the volume.

```powershell
docker compose logs -f app
docker compose down
```

To enable local inference, start the optional profile:

```powershell
docker compose --profile local-ai up --build -d
docker compose --profile local-ai ps
```

The first local-AI start downloads the pinned Ollama image and the configured model into Docker-managed storage. The default model is `qwen3:1.7b`; no fallback model is configured. Ollama is reachable only on the Compose network, and cloud features are disabled. NVIDIA GPU acceleration is configured for the optional service. See [`.env.example`](.env.example) before changing model settings.

The application image runs as a non-root user with a read-only root filesystem, dropped Linux capabilities, resource limits, and a health check. Playwright Python and the matching headless browser are installed inside the image.

## Rule-Based Analysis

Rule-based analysis is the default and works without network access to an AI service. It derives modules from observed DOM and accessibility signals, then generates tests only when the evidence supports a safe check. Unknown business expectations, state-changing actions, and unsupported interactions are not reported as verified passes.

## Local LLM Integration

The optional `local-ai` Compose profile runs Ollama with Qwen3 1.7B. The model receives bounded summaries and application-generated observation IDs rather than full page HTML. Its output must pass JSON/Pydantic validation and cite real observations. Suggestions remain explicitly marked as AI-generated; the model cannot browse, execute tools, or change deterministic test outcomes.

The model card lists Qwen3 1.7B under Apache-2.0: [official model card](https://huggingface.co/Qwen/Qwen3-1.7B). Model files live in a Docker volume and are not part of this repository.

## Self-Healing Mechanism

When a recorded locator fails, the runner tries a bounded alternative based on an observed accessible role, name, label, placeholder, or text. A replacement is accepted only when it resolves uniquely and visibly. Ambiguous or missing alternatives stay failed or require manual review; the system does not silently broaden a selector.

## Test Automation Workflow

1. Validate the supplied URL and resolved destination.
2. Crawl the supplied origin within page/depth limits.
3. Validate rendered pages and stop on access blocks or missing evidence.
4. Snapshot visible DOM and accessibility signals.
5. Discover modules and generate evidence-linked scenarios.
6. Run only safe, bounded checks in isolated browser contexts.
7. Classify each outcome and persist the report under `/data`.
8. Review results in the dashboard or export HTML, JSON, or CSV.

Run the GPU-free unit and regression suite inside Docker:

```powershell
docker compose up --build -d app
docker compose exec -T app python -m pytest -q
docker compose exec -T -e RUN_COMPOSE_E2E=1 app python -m pytest -q tests/test_compose_e2e.py
```

The E2E test uses the bundled local demo and controlled local fixtures. It does not crawl Amazon or another external site.

## Benchmark Results

These figures come from separate recorded experiments and are not one combined success rate. The cross-site report reused stored observations from five public test sites on 2026-12-10; the local-AI comparison reused those observations without recrawling.

| Experiment | Observed result | Scope and interpretation |
| --- | --- | --- |
| Cross-site discovery and scenario generation | 5 sites, 81 crawled pages; 78 pages classified `ready`; 444 generated scenarios | The other 3 pages were classified as 2 access-blocked pages and 1 site error. |
| External-site test sample | 24 scenarios executed: 22 PASS and 2 FAIL; 420 NOT_RUN | 420 is derived as 444 generated minus the 24 executed sample. The 22/2 split applies only to the executed sample. |
| Unit and regression suite | 36 passed, 1 skipped | Run in the application Docker image; the skipped test is an opt-in Compose contract test. |
| Compose E2E | 1 passed | Separate run against the local demo and controlled 202/redirect fixtures. |
| Local AI comparison | Qwen3 1.7B returned 5 schema-valid responses from 5 stored-site requests | Mean response time 15.6 seconds; peak model VRAM 1.71 GB, Ollama RAM 1.09 GB, measured GPU utilization 93%. This is an observed setup, not a universal speed or hardware guarantee. |

The five cross-site datasets were Books to Scrape, SauceDemo, The Internet, DemoQA, and UI Testing Playground. Detailed methods and limitations are in [benchmark notes](documentation/benchmark-results.md) and the [Turkish validation report](documentation/final-validation.md).

## AI Evaluation

The local-AI experiment compared rule-based and Qwen3 analysis on the same stored observations. Both matched 8 independently labeled modules and missed the same 1 label. The label set does not include complete negative labels, so overall precision, recall, and F1 are not reported.

Five additional AI module suggestions were independently reviewed: 3 module presences were confirmed from saved observations, 1 suggestion was a wrong classification, and 1 could not be verified. One of the three confirmed modules cited an unrelated observation ID; its presence was confirmed separately, so the model's citation was still incorrect. These results show both useful discoveries and unsupported AI output; they are not a general model accuracy score.

## Hardware Requirements

- **Rule-based mode:** Docker-capable machine; no GPU or model download required.
- **Local AI mode:** Docker with NVIDIA GPU support is configured and was used in the recorded experiment. The Qwen3 1.7B run peaked at 1.71 GB of model VRAM and 1.09 GB of Ollama RAM. Leave additional memory for the operating system, Docker, and the browser. CPU-only local inference has not been benchmarked here.

## Screenshots

These images are captured from the running application and stored comparison output; they are not mockups.

| View | Screenshot |
| --- | --- |
| Main dashboard | ![Main dashboard](documentation/screenshots/dashboard.png) |
| System discovery map | ![System discovery map](documentation/screenshots/system-map.png) |
| Test scenarios | ![Test scenarios](documentation/screenshots/test-scenarios.png) |
| Test results | ![Test results](documentation/screenshots/test-results.png) |
| Local AI analysis | ![Local AI analysis](documentation/screenshots/local-ai-analysis.png) |
| Comparative report | ![Comparative report](documentation/screenshots/comparative-report.png) |
| BLOCKED analysis report | ![BLOCKED analysis report](documentation/screenshots/blocked-report.png) |

## Security and Ethical Usage

- Use the crawler only on sites you own or are authorized to test.
- Crawled page content is untrusted data. It is not executed as instructions.
- The crawler stays on the supplied origin, uses bounded low-rate discovery, and rejects private, loopback, link-local, and reserved destinations.
- Access challenges stop the scan. CAPTCHA or other access controls are never bypassed.
- The automation does not sign in, submit forms, purchase, create accounts, delete data, or otherwise change remote state.
- Keep `.env`, API credentials, SQLite databases, Docker volumes, model files, raw logs, and raw run reports out of Git.
- Reports and screenshots may contain target URLs or page content; review them before sharing.

## Known Limitations

- The 24 executed external-site checks are a sample of 444 generated scenarios; 420 were not run.
- A discovered UI structure does not prove its business behavior or accessibility conformance.
- Dynamic third-party sites can change or block requests; challenge pages are reported as blocked and are not retried to evade the control.
- AI can misclassify modules or cite evidence that does not support a suggestion. Human review and complete independent labels are still needed.
- The 4B model was not evaluated comparably after a single request timed out; no quality or resource comparison is claimed for it.
- GPU acceleration depends on the host Docker/NVIDIA configuration. Local AI is optional; the rule-based mode remains available without it.

## Future Improvements

- Expand independently labeled site/module datasets, including explicit negative labels.
- Add more authorized local fixtures for business-rule contracts and accessibility checks.
- Improve support for long-running analyses and user-facing progress detail.
- Extend CI with additional supported Docker platforms after reproducible validation.

## License

The original project code is licensed under the [MIT License](LICENSE). Third-party packages and the optional Qwen model remain under their respective licenses; see [third-party notices](THIRD_PARTY_NOTICES.md).

## Author

**Kader Yaprak** · [GitHub profile](https://github.com/yaprak817)
