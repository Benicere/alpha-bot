# Alpha Bot · why I dropped a signal that looked better

[Español](README.es.md) · [Experiment files](reports/experimentos/) · [Incident reports](docs/postmortems/) · [![tests](https://github.com/Benicere/alpha-bot/actions/workflows/tests.yml/badge.svg)](https://github.com/Benicere/alpha-bot/actions/workflows/tests.yml)

In [experiment 02](reports/experimentos/02_senal_compuesta_oi.md) one candidate's profit factor rose
from 1.44 to 2.30. Splitting the data revealed just 50 trades in the later period, down from 600.
The best parameters also moved to a different region of the grid. That shift met the rejection
criterion in the report, so I dropped the strategy.

![Trade counts for oi2 in two periods of different lengths](docs/exp-02.svg)

## What the public record can show

The first public commit is a snapshot of a private research repository, [reports](reports/experimentos/) included.
Their dates are author-reported. The public history starts with that snapshot, so it cannot
independently establish when I chose the criteria for completed experiments.
[Experiment 04](reports/experimentos/04_trader_deepseek.md) distinguishes the reported
start date from the later sign-off.

Compare the reports with their published baseline to see subsequent changes.
After installing dependencies, run the [parity tests](tests/test_simlab_paridad.py)
to check the simulator against the bot.

    git diff $(git rev-list --max-parents=0 HEAD) HEAD -- reports/experimentos/
    python -m pytest tests/test_simlab_paridad.py -q

## Current experiment

The system covers data collection, simulation, execution and monitoring. All trading is on paper.
I am comparing DeepSeek predictions with and without news, alongside random and buy-and-hold
controls. The primary outcome at 180 days is daily direction accuracy. Experiments 05 and 06
study portfolio variants.

## Quick start

    python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
    .venv/Scripts/python -m pytest

Running the bot itself needs PostgreSQL, a `.env` (template in `.env.example`) and the
migrations: see [docs/MANUAL.md](docs/MANUAL.md) §2 (Spanish).

## Tests

    .venv/Scripts/python -m pytest          # fast suite, offline; runs before every commit
    .venv/Scripts/python -m pytest -m e2e   # against a throwaway PostgreSQL database

Risk management, execution, signal math, the strategies, parity between the bot and its
backtest, and the operational tooling. The count is whatever `pytest --collect-only` says.

## How it works

Each strategy lives in its own module (pure `core.py` + loop + portfolio) with its own tables
and entry point; `src/main.py` picks the one enabled in config and refuses to start two. A
collector keeps market data fresh, an hourly healthcheck alerts by Telegram on stale data, and
four SLOs (each threshold traced to a real incident) are graphed in Grafana. Full detail:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (Spanish).

## How the theses died (the method)

| What was tested | Verdict | Cause of death |
|---|---|---|
| Funding mean reversion, global percentile | dead | honest PF 0.85–1.21 |
| Per-pair percentile | dead | optimum jumps grid zone between periods |
| Funding + open interest | dead | signal went extinct (600 → 50 trades in 2024–26) |
| Cross-exchange funding arbitrage | dead | costs > spread (APY −0.15%) |
| Quarterly basis trade | dead | median 5.15%, below a savings account |
| Liquidation-cascade reversion | dead | 1.8 trades/month: no frequency |
| Delta-neutral carry | dead in practice | 54 days live returned $0.03; the bot traded 8 coins where the backtest validated 36 |
| Trend following + vol targeting (BTC/ETH) | alive, archived | backtest 15–25%/yr, −25% max drawdown, replay-verified; 87 days of paper with a single signal |
| ~1,700 runs outside crypto (5 families) | 4 dead, 1 candidate | the survivor is a capital split (60/40 + the bot), not a new strategy |
| DeepSeek trader (LLM reading the news) | in progress | verdict 2027-05-01 by its predictions, not its capital |

## Engineering highlights

- **Written rules** ([docs/RULES.md](docs/RULES.md)): one file/one responsibility, pure functions
  apart from I/O, config out of code, and *every tool that simulates something is tied to what
  was validated by a test* (learned the hard way, six times).
- **Observability born from an incident**: a collector ran 42 days with 4 of 5 loops dead behind a
  silent `except`. Response: per-table freshness checks, a one-screen status command, SLOs, and
  written [post-mortems](docs/postmortems/).
- **Parity checks**: a replay runs the bot's real code over 6 years and compares it signal by
  signal with the backtest.
- **Versioned everything**: Alembic migrations (an e2e test rebuilds the schema from zero),
  idempotent data scripts with dry-run, a pre-commit hook that blocks red commits.
- **Nothing deleted**: four strategies coexist; switching is one config line.

## Project structure

| Folder | What lives there |
|---|---|
| `src/` | The bot: `llm_trader/` (live), `trend/`, `carry/`, `loops/` + `signals/` (funding), `collector/`, `execution/` |
| `tools/` | `ops/` (healthcheck, status), `analysis/` (backtests, replay, simulation engine), `periodic/` (sweep) |
| `tests/` | `health/`, `stress/`, `e2e/` and the strategy tests |
| `migrations/`, `sql/` | Alembic schema migrations and versioned data scripts |
| `grafana/`, `docker-compose.yml` | Dashboards as code, one Grafana per strategy |
| `reports/experimentos/` | The pre-registered experiment dossier |
| `Alternativas/`, `afuera/`, `patio_de_recreo/` | Exploration records (historical, untouched) |
| `docs/` | Architecture, manual, rules, roadmap, decisions, post-mortems, the full study (`.tex`) |

## Documentation

All in Spanish.

| Doc | Answers |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How is it built, what does each piece do? |
| [docs/MANUAL.md](docs/MANUAL.md) | How do I set it up, deploy, recover, troubleshoot? |
| [docs/RULES.md](docs/RULES.md) | Which project rules must never be broken? |
| [docs/ROADMAP.md](docs/ROADMAP.md) | What is running now, what's next, what was done? |
| [docs/decisions/](docs/decisions/) | Why was this chosen, and what would reopen it? |
| [docs/postmortems/](docs/postmortems/) | What broke, what it cost, what prevents it? |
| [docs/guia_alpha_bot.tex](docs/guia_alpha_bot.tex) | The whole story, written as a study |

## What I learned

There are four sources of sustainable return: a service rendered, a structural advantage, a risk
premium others won't take, and work. A promised return that can't name which one it comes from is
survivorship or a scam. And a test written with the author's own assumption passes green: none of
the documented incidents was found by a test; they were found by running what was assumed to work
and comparing against an external source.

## License

MIT. See [LICENSE](LICENSE).
