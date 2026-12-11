# Third-Party Notices

The project license applies to original project files only. Direct Python dependencies are installed from their published packages during the Docker build; they are not vendored into this repository. Their own licenses and notices remain in force.

## Direct Python dependencies

| Package | Pinned version | License | Upstream license |
| --- | ---: | --- | --- |
| FastAPI | 0.135.1 | MIT | [LICENSE](https://github.com/fastapi/fastapi/blob/master/LICENSE) |
| Uvicorn | 0.41.0 | BSD-3-Clause | [LICENSE](https://github.com/encode/uvicorn/blob/main/LICENSE.md) |
| Playwright Python | 1.64.1 | Apache-2.0 | [LICENSE](https://github.com/microsoft/playwright-python/blob/main/LICENSE) |
| pytest | 9.0.2 | MIT | [LICENSE](https://github.com/pytest-dev/pytest/blob/main/LICENSE) |
| HTTPX | 0.28.1 | BSD-3-Clause | [LICENSE](https://github.com/encode/httpx/blob/master/LICENSE.md) |
| Pydantic | 2.12.5 | MIT | [LICENSE](https://github.com/pydantic/pydantic/blob/main/LICENSE) |
| python-dotenv | 1.2.1 | BSD-3-Clause | [LICENSE](https://github.com/theskumar/python-dotenv/blob/main/LICENSE) |
| pandas | 3.0.1 | BSD-3-Clause | [LICENSE](https://github.com/pandas-dev/pandas/blob/main/LICENSE) |

This is an inventory of the direct entries in `requirements.txt`, not a complete software bill of materials for every transitive dependency or operating-system package. Distribution of the built Docker image must retain the notices required by the licenses of everything it contains.

## Docker Python runtime inventory

The Docker image built for this review contained 30 Python distributions, and all 30 exposed license metadata. The following is a point-in-time inventory of the resolved Python environment; transitive versions can change because `requirements.txt` pins direct dependencies but is not a complete lockfile.

| Distribution | Version | License metadata |
| --- | ---: | --- |
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| certifi | 2026.11.20 | MPL-2.0 |
| click | 8.5.1 | BSD-3-Clause |
| fastapi | 0.135.1 | MIT |
| greenlet | 3.5.6 | MIT AND PSF-2.0 |
| h11 | 0.16.0 | MIT |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpx | 0.28.1 | BSD-3-Clause |
| idna | 3.21 | BSD-3-Clause |
| iniconfig | 2.3.1 | MIT |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pandas | 3.0.1 | BSD-3-Clause |
| pip | 25.0.1 | MIT |
| playwright | 1.64.1 | Apache-2.0 |
| pluggy | 1.7.0 | MIT |
| pydantic | 2.12.5 | MIT |
| pydantic_core | 2.41.5 | MIT |
| pyee | 14.0.0 | MIT |
| Pygments | 2.21.0 | BSD-2-Clause |
| pytest | 9.0.2 | MIT |
| python-dateutil | 4.0.0 | BSD-3-Clause |
| python-dotenv | 1.2.1 | BSD-3-Clause |
| starlette | 1.10.0 | BSD-3-Clause |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| tzdata | 2026.6 | Apache-2.0 |
| uvicorn | 0.41.0 | BSD-3-Clause |

The `certifi` distribution includes a Mozilla CA certificate bundle with an MPL-2.0 notice; its license is separate from the project's MIT license. Keep its upstream notice and comply with its source-availability terms if redistributing a built image. Mozilla describes the MPL as file-level copyleft that permits combination with code under other licenses; see the [certifi license](https://github.com/certifi/python-certifi/blob/master/LICENSE) and [Mozilla MPL FAQ](https://www.mozilla.org/en-US/MPL/2.0/FAQ/). The Playwright browser payload and Debian operating-system packages have their own notices and are outside this Python distribution inventory.

## Optional local AI runtime

- [Ollama](https://github.com/ollama/ollama) is MIT-licensed.
- [Qwen3 1.7B](https://huggingface.co/Qwen/Qwen3-1.7B) is listed as Apache-2.0 in its official model card. Model files are downloaded into a Docker volume at runtime and are not committed here.
