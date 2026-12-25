# Opportunity Chasing

[Lire en français](README.md)

You ask a question about the stock market. Teams of AIs do research, contradict each other and vote in a 3D meeting room. The Boss then explains the decision in everyday words: buy, wait or avoid.

![The meeting room: five teams around the table, the Boss in the middle](docs/images/salle.png)

The program places no order and never asks for your broker credentials. It looks for risky bets: you can lose the whole amount you put in.

## Opening the room

1. On Windows, double-click `Ouvrir la salle.cmd`. Elsewhere, run `uv run -m backend.serveur`.
2. The page opens at `http://127.0.0.1:8765`.
3. Ask your question, or click "Watch a demo" to see a made-up meeting.

First time on this PC? Start with [the installation](#installation).

The page is in French by default. To switch, open "Réglages" (Settings), pick English and save.

### From a phone

By default, the room can only be reached from the PC. To also open it to a phone on the same network:

1. Close the room if it is open, then run `uv run -m backend.serveur --telephone`.
2. If Windows shows a firewall alert, allow access for private networks only.
3. On the phone, open the address shown in the program window and enter the code. Check that the address shown is the one of your network: with a VPN on, it may be the VPN's, so turn the VPN off.

The code works once, for 5 minutes, and locks after 5 mistakes. The phone then stays connected until the program stops. Only one device gets in per launch: for a new code, restart the program.

**The connection is plain HTTP, with no encryption.** Someone listening to the network can read the code and the meetings, and take over your session. A connected device can start meetings and change the settings, and so spend your subscriptions. Only use this option on a network you trust, such as your own at home, never on public Wi-Fi.

## What you can ask

The Boss reads the question and only calls the teams that are useful.

| Example | Who works | What you get |
|---|---|---|
| "Should I buy Nvidia?" | All teams, with a vote | A decision, a stake and an exit price |
| "What should I invest in?" | Radar first, then all teams on one company | A report on the world and on insider purchases, then a decision |
| "What is a stop?" | The Boss alone | A short definition |
| "Why is Bitcoin falling?" | Radar and Alpha | An explanation with its sources |
| "How much should I put into Nvidia with €150?" | Vault and Veto | A calculation, with no advice to buy |
| "A pancake recipe?" | Nobody | A refusal: off topic |

When in doubt, the full meeting takes place.

## How it works

```mermaid
flowchart TD
    Q["Your question"] --> TRI{"The Boss sorts it"}
    TRI -->|"off topic"| NON["Polite refusal"]
    TRI -->|"definition, market, calculation"| REP["Answer with sources, no vote"]
    TRI -->|"buy, sell, search"| DATA["Collection: prices, news, cash, stake"]
    DATA --> ALPHA["Alpha studies the price"]
    DATA --> RADAR["Radar searches the web"]
    ALPHA --> VETO["Veto attacks their opinions"]
    RADAR --> VETO
    VETO --> VOTE["Debate, then vote"]
    VOTE --> REGLE{"Fixed rules in Python"}
    REGLE --> A["Buy"]
    REGLE --> B["Wait"]
    REGLE --> C["Avoid"]
    A --> EXP["The Boss explains, the logbook records"]
    B --> EXP
    C --> EXP
```

A meeting covers one company, with a single round of debate. Alpha and Radar give their opinion without seeing each other's. Veto then reads both and looks for the flaws.

The AIs give opinions and votes. The decision, the stake and the exit price are computed by Python rules that no AI can change.

### When you do not name a company

Radar then starts from what is happening in the world, not from a list of companies:

1. Python scripts read about 210 free sources: major media, trade press, official sources and upcoming dates. They also look at what company insiders are buying. This part uses no AI.
2. A small AI picks the pages to open and the points to check on the web.
3. A large AI connects the events and suggests zero to five affected companies.
4. A final check looks for anything that contradicts the report. Errors it finds are corrected and shown.

Python then removes companies that your broker does not list, that trade too little or that are short of cash. If several remain, the teams debate to pick one, then study it and vote.

The research takes 4 to 5 minutes and reads between 290,000 and 410,000 tokens. The details are in [Radar's workflow](docs/RADAR.md) (in French).

### Which team uses which model

| Team | Its job | Main model | Backup if it fails |
|---|---|---|---|
| Boss | Sorts the question, picks a lead, explains the decision | Claude Opus | Claude Sonnet |
| Alpha | Trend, volume, risk and fees | GPT-6.3 Astra (high) | Gemini 4 Neon (medium) |
| Radar | World overview, insider purchases, links between events and risks, with the web | Claude Opus | Claude Sonnet |
| Veto | Flaws, unsourced figures, traps | Gemini 4 Carbon (high) | None |
| Vault | Stake, fees and exit price | No AI: a Python calculation | Not applicable |
| Oracle | Chance of a rise | Chronos 3 Large and Kronos Base, on your PC | None, and it does not vote for now |

The three voting teams each use a different family of AI, so they don't make the same mistakes. If Alpha switches to its backup, it shares Veto's family (Gemini). If a team has no backup and fails, its vote is missing: the program then cannot answer "buy".

Oracle is not allowed to vote. On 24 December 2026, both of its models were tested on 40 assets and past prices since September 2025: they guess the direction of the price 48 to 51% of the time. Answering "it goes up" every time scores 52 to 54%. The previous models (`chronos-3-base` and `kronos-small`) had failed the same test.

### How the models are reached

```mermaid
flowchart LR
    R["Meeting"] --> CC["Claude Code<br/>your subscription"] --> CL["Claude Opus and Sonnet"]
    R --> AR["agent-run and Antigravity<br/>your Google subscription"] --> GE["Gemini 4 Carbon and Neon"]
    R --> CO["agent-run and Codex<br/>your ChatGPT subscription"] --> GP["GPT-6.3 Astra"]
    R -.->|"optional"| S["Strata<br/>on your PC"] --> QW["Qwen 4"]
    R --> PY["Python scripts<br/>free"] --> YF["Yahoo Finance, news feeds,<br/>world events, trials, SEC"]
```

No paid API key is needed: Claude, Gemini and GPT use your subscriptions, with their limits. By default, your question and the meeting file are sent to Anthropic, Google and OpenAI. If you choose Qwen in "Settings", the text of those teams stays on your PC.

### Choosing the models

In the page, click "Settings" and choose an AI and a backup for each team. You can also edit `reglages.toml` by hand:

```toml
[equipes.controle]
ia = "antigravity/gemini-4-carbon-high"
relais = ""
delai = 900
```

`ia` is the main AI, `relais` the backup, `delai` the time limit in seconds.

| Team | Accepted names |
|---|---|
| Boss | `qwen`, `claude/haiku`, `claude/sonnet`, `claude/opus` |
| Radar | `claude/haiku`, `claude/sonnet`, `claude/opus` |
| Alpha and Veto | The same as the Boss, `antigravity/<model>`, `codex/<model>` and `copilot` |

The change applies from the next meeting, with no restart. If a value is wrong, the page says what to fix. Keep a different family for Alpha, Radar and Veto: they will not make the same mistakes.

### Language, currency and broker

In "Settings", choose Français or English: the page reloads, and the AIs answer in that language. You also choose the currency of your amounts (EUR, USD, GBP or CHF) and the name of your broker. The list of companies is only read for Trade Republic. With another broker, or none, the page asks you to check with them.

The same values are in `reglages.toml`:

```toml
langue = "en"

[compte]
devise = "EUR"
courtier = "Trade Republic"
```

The stake calculation keeps a fee of 1 unit of the chosen currency per order, and the logbook results stay in euros.

### The verdict rule

| Verdict | Condition |
|---|---|
| Buy | Alpha, Radar and Veto vote yes, Oracle does not vote no, and the price is up to date |
| Avoid | Veto and at least one other vote no because of a serious flaw |
| Wait | Every other case, including a missing vote |

This rule is not in the settings. It lives in `backend/regles.py`.

## Where the project stands

| Part | Status |
|---|---|
| 3D room, demo and the Boss's explanation | Done |
| Sorting questions | 53 test questions (in French), 0 errors with Claude Opus (24 December 2026) and with Claude Sonnet |
| Full meeting with a vote | Two real meetings completed on 23 and 24 December 2026 with all three votes, in 6 min 30 and 7 min 15; Veto takes more than half of that time |
| Radar's broad research | Working; several full runs on 25 December 2026. Two AIs rated the potential of the ideas in one of them: 6.5 and 5 out of 10 |
| Insider purchases | Working for American companies; large investors and elected officials are still missing |
| Stocks with unusual volume, news, clinical trials, public contracts | Working; some sources sometimes refuse to answer |
| Live world events (conflicts, cyber, earthquakes, disasters, ports, ships) | Working; a failing source blocks neither the others nor the meeting |
| Presence of the company in Trade Republic's public list | Recognises the 18 companies tried; cryptos are not in it, and an absence does not prove everything |
| Choosing each team's AI in the page | Done |
| Logbook comparing the advice with an automatic pick | Tested, still empty |
| Price forecasting | `chronos-3-large` and `kronos-base` tested on 24 December 2026: worse than always answering "it goes up", so Oracle does not vote |

Ongoing work is in the [GitHub issues](https://github.com/MonsieurNikko/Opportunity-Chasing/issues).

## What the test on the past says

The screening rule was replayed on 907 simulated purchases:

| Measure | Result |
|---|---|
| Average gain per purchase | +4.17% |
| Median gain | −0.3% |
| Winning purchases | 48.5% |
| Worst purchase | −57.9% |
| World stocks, for comparison | +0.83% |

More than one purchase in two lost money, and the average comes from a few large gains. The test only includes companies that still exist, which flatters the result. It does not test the AIs' decisions either.

## Installation

You need [uv](https://docs.astral.sh/uv/) and Git. A meeting also needs Claude Code and the local `agent-run` command, which is not provided here.

```
uv sync
git clone --filter=blob:none --sparse https://github.com/koala73/worldmonitor data/worldmonitor
git -C data/worldmonitor sparse-checkout set shared
git -C data/worldmonitor checkout 6a684da7f7104be1b76cceb623419b9b587a855f
```

World Monitor provides the list of news feeds. Its code is neither copied nor run. The `data/` folder stays on your PC.

### Data sources

- **News feed catalogue**: World Monitor (list of feeds only, no code copied or run).
- **Live world events** (no key): public RSS feeds for conflicts, The Record and DataBreaches for cyber, USGS for earthquakes, GDACS for disasters, IMF PortWatch for ports, and UKMTO for maritime incidents (Crown copyright, Open Government Licence v3.0).
- **Trade press and official rules**: energy, shipping, health, chips, data centres, US Federal Register, European Commission, WTO.
- **Insider purchases**: OpenInsider, confirmed by Yahoo Finance.
- **Markets and companies**: Yahoo Finance, ClinicalTrials.gov, USAspending, arXiv, Hacker News, Trade Republic's public list.

## Local Qwen 4 with Strata (optional)

[Strata](https://github.com/Niko1221/Strata) (MIT licence) runs Qwen 4 on your PC for Boss, Alpha or Veto if you choose it in "Settings" (or `reglages.toml`). It is no longer used by default. The first launch downloads about 27 GB. The model then takes 10 to 11 GB of graphics card memory, and a lot of RAM while loading: close your games first.

Measured on 24 December 2026 on six short, made-up files, with Alpha's instructions: 12 readable answers out of 12, 27 seconds on average and 47 at most. A real file is longer, so it takes more time. If Qwen is off, too slow or unreadable, the backup chosen in "Settings" answers instead.

```
strata launch --model compact --family qwen4-35b-a3b --context 32k --vision off --ple q4 --access local --port 8081
```

## Asking a question from Claude Code

Open Claude Code in this folder, then:

```
/conseil nvidia
/conseil j'ai 150 €
```

## Commands

| Command | Result |
|---|---|
| `uv run -m backend.serveur` | Opens the meeting room at `http://127.0.0.1:8765` |
| `uv run -m backend.serveur --telephone` | Also opens the room to phones on the local network, with an access code |
| `uv run -m backend.reunion nouvelle` | Starts a meeting (question on standard input, `--montant` option for the amount) |
| `uv run -m backend.outils.marche scan` | Stocks with unusual volume |
| `uv run -m backend.outils.marche snapshot NVDA` | Price and risk of a stock |
| `uv run -m backend.outils.marche mise 150 NVDA` | Suggested stake, fees and possible loss |
| `uv run -m backend.outils.marche backtest` | Test on the past |
| `uv run -m backend.outils.veille news NVDA` | Company news and live world events |
| `uv run -m backend.outils.collecte --lignes --sans-archive` | The 250 items Radar would read right now |
| `uv run -m backend.outils.investisseurs` | Recent insider purchases |
| `uv run -m backend.outils.veille essais` | Upcoming clinical trials |
| `uv run -m backend.outils.veille contrats` | Recent public contracts |
| `uv run -m backend.outils.veille recherche` | Scientific publications |
| `uv run -m backend.outils.veille sante MLYS` | Cash and insider purchases |
| `uv run -m backend.outils.disponible NVDA` | Whether the company is in Trade Republic's public list |
| `uv run -m backend.outils.carnet score` | Results of past advice |
| `uv run -m backend.outils.moniteur --boucle 30` | Tracking page rebuilt every 30 minutes |
| `uv run --script backend/outils/prevision.py prevoir NVDA --horizon 21` | Rise forecast for a company |
| `uv run pytest -q` | Offline tests |
| `node --test tests/lecture.test.mjs tests/page.test.mjs` | Tests of the meeting player (Node.js 22 or newer) |

The monitor writes its page to `data/moniteur.html` (in French).

## Read next

These files are in French.

- [docs/RADAR.md](docs/RADAR.md): Radar's research, step by step (in French)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): folder layout, log contract and extension points
- [SPEC.md](SPEC.md): the exact role of each module
- [The meeting script](.claude/skills/conseil/SKILL.md): the instructions given to the AIs
- [PRODUCT.md](PRODUCT.md): who the project is for and what it refuses to do
