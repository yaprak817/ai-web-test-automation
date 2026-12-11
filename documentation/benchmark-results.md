# Recorded Benchmark Results

The figures below come from distinct experiments performed on 2026-12-10 and 2026-12-11. They use different datasets and scopes. They must not be combined into a single pass rate.

## Cross-site discovery and test sample

The comparison reused stored site reports for Books to Scrape, SauceDemo, The Internet, DemoQA, and UI Testing Playground. It contains 81 crawled pages across five sites.

| Measure | Recorded value | Meaning |
| --- | ---: | --- |
| Crawled pages | 81 | Pages present in the recorded crawl reports. |
| Pages classified `ready` | 78 | Ready-page counts summed from the page validation summaries. |
| Other page classifications | 2 `blocked`, 1 `site_error` | Access challenges and site errors are page states, not test failures. |
| Generated scenarios | 444 | Scenarios produced from discovered evidence. |
| Executed external-site sample | 24 | A bounded subset of generated scenarios. |
| Executed sample outcomes | 22 PASS, 2 FAIL | These outcomes describe only the 24 executed checks. |
| Not run | 420 | Derived from 444 generated scenarios minus 24 executed scenarios. |

The reference is the locally recorded `site-comparison-final-20261210` result. Raw site reports are excluded from this repository because they contain full target URLs, observations, and report details. The aggregate values above were verified from the report summary and per-site page validation counts.

## Automated test suites

These are separate software checks against the project and its bundled local demo, not the 24 external-site test sample.

| Suite | Result | Scope |
| --- | --- | --- |
| Unit and regression tests in Docker | 36 passed, 1 skipped | The skipped test is the opt-in Compose E2E test; it is run separately below. |
| Compose E2E in Docker | 1 passed | Local demo scan, report exports, locator healing, and controlled HTTP 202/redirect fixtures. |

The E2E suite does not crawl Amazon or another external site. Docker CI runs without a GPU; no local-model quality claim is made by that suite.

## Local LLM comparison

The comparison reused the same 81 stored observations and did not recrawl the sites. It ran five local Qwen3 1.7B analysis requests.

| Measure | Recorded value |
| --- | ---: |
| Schema/Pydantic-valid responses | 5 of 5 requests |
| Mean response time | 15.591 seconds |
| Peak model VRAM | 1.71 GB |
| Peak Ollama RAM | 1.09 GB |
| Peak GPU utilization | 93% |
| Peak CPU use | 57% of the configured four-core limit |

The observed run used NVIDIA GPU acceleration. These values describe one environment and are not universal performance guarantees. One Qwen3 4B request timed out at 90 seconds, so there is no comparable accuracy or memory result for that model.

## Independent review of additional AI suggestions

Five AI-only module suggestions were reviewed against saved DOM and accessibility observations:

| Suggestion | Review |
| --- | --- |
| SauceDemo `form` | Module presence independently confirmed; no form was submitted. |
| DemoQA `navigation` | Same-origin navigation link independently confirmed. |
| DemoQA `search` | Search control independently found on a saved page, but the model cited an unrelated observation ID. |
| The Internet `search` | Incorrect classification: the observed control filters examples and is not evidence of site search. |
| `accessibility` | Not verified as a separate module or as WCAG conformance. |

Thus, 3 of the 5 suggestions had independently observed module presence, 1 was a wrong classification, and 1 remained unverified. One of the 3 confirmed module-presence results still had a faulty evidence citation. This small review is not a general precision score.

The rule-based and local-AI comparison each matched 8 selected positive module labels and missed the same 1 label. Complete independent negative labels were unavailable, so overall precision, recall, and F1 are not reported.

## Evidence and limitations

- The aggregate source reports are local artifacts and are intentionally not published.
- `ready` describes page validation evidence; it does not certify site functionality or accessibility.
- `PASS` and `FAIL` apply only to the 24 executed external checks. The remaining 420 generated scenarios were not run.
- A discovered control does not establish its expected business behavior. Form submission, sign-in, purchase, account creation, deletion, and remote state changes are out of scope.
- The AI review is a small, manually inspected sample. Both correct suggestions and incorrect or unsupported outputs are documented above.

For more Turkish implementation and security notes, see the [final validation report](final-validation.md).
