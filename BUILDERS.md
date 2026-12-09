# Grok in a voice turn

I built this self-hosted template after operating Big Umnik, a voice assistant for Yandex Alice. A speaker needs to answer within a short turn. I wanted another developer to be able to reproduce what the listener hears when Grok is fast, and what happens when the same integration runs out of time.

I led development of Big Umnik. Our June 21, 2026 product snapshot recorded **5,506 cumulative skill requests** and **188 distinct user IDs**. On July 8 the deployment dashboard recorded **4,960 model calls during the preceding week**, with Grok 4.20 in use. These are owner-reported figures from the earlier product. I released this reusable template in December.

## Run the public example

The offline demo sends fictional Alice webhook requests through the Flask application. A completed provider reply reaches the listener. A deliberately delayed reply triggers the local fallback, and the journal records the eventual provider outcome separately. The demo uses a temporary SQLite database and a simulated provider. The comparison in CI uses the checked-in transcript. [Demo output](examples/offline-dialogue.txt) · [Demo source](demo.py) · [CI](https://github.com/limonocode/alice-grok-selfhost/actions/workflows/test.yml)

## Where Grok contributed

- **Runtime.** With an owner-provided key, the skill sends the current utterance and the compiled system instructions to the xAI Responses API. The owner controls the model and daily limit. The runtime has two provider slots and waits up to 2.25 seconds on each admitted voice turn. [Provider](provider.py) · [Voice handler](skill.py)
- **Development.** On December 9, 2026, I used the xAI API with `grok-4.20-0309-non-reasoning` to review token-usage parsing. Grok suggested extracting a helper. I adapted it so that malformed optional usage fields preserve the answer and added regression tests. The saved API receipt reports 725 total tokens for this development call. [Implementation at the original commit](https://github.com/limonocode/alice-grok-selfhost/blob/45c150cd388728b722d639db542281bf53f307a3/provider.py) · [Original regression tests](https://github.com/limonocode/alice-grok-selfhost/blob/45c150cd388728b722d639db542281bf53f307a3/tests/test_diagnostics.py)
- **Live integration check.** In a separate lab I tested three persona configurations across two skills and compared the prompt preview with the instructions sent to Grok. Three scripted sessions on December 9 produced seven recorded model calls. All seven returned HTTP 200 on `grok-4.20-0309-non-reasoning`. They used 6,309 tokens in total. Call durations recorded by the lab ranged from 634 to 2,266 ms. The CSV groups calls by scripted session and includes only model, timing, HTTP status and token counts. These timings cover individual model calls in the lab. Measuring end-to-end voice latency is part of the next experiment. [Seven recorded calls](examples/live-lab-calls.csv)

## Live voice benchmark

On December 9, 2026, I sent 50 synthetic English utterances to each of two Grok models through a local Alice webhook. Grok 4.20 Non-Reasoning delivered **46 useful replies in time** at a p95 webhook latency of **1.450 seconds**. Grok 4.3 with reasoning disabled delivered **44** at **2.032 seconds**. The 100 calls cost **$0.0243543** according to the xAI receipts, including the late call that triggered a fallback. The report publishes all first replies, the rubric ratings and exact costs. [Live benchmark results](https://github.com/limonocode/grok-builder-skills/tree/main/benchmarks/voice-deadline/results/2026-12-09)

With Grok for Builders, I would repeat the comparison on fresh speech-oriented scenarios, with independent ratings and transport measurements through the platform. This run gives a reference model and concrete prompt failures to fix first. [Scenarios and replay instructions](https://github.com/limonocode/grok-builder-skills/tree/main/benchmarks/voice-deadline)

## Related work

- **Limonchela Reader** extracts an article, asks Grok to write a spoken briefing and can generate an MP3 with Grok Voice. The repository includes an English article and its recorded narration. [Limonchela Reader](https://github.com/limonocode/limonchela-reader)
- **Grok Builder Skills** publishes workflows adapted from my Grok Bot practice. Alice Voice QA includes a dialogue checker, eleven fictional turns and a failing report. [Grok Builder Skills](https://github.com/limonocode/grok-builder-skills)
- **Grok and Wordstat** records a real Grok tool call that obtained a cost quote from a running MCP service with the paid lookup disabled. [Wordstat trace](https://github.com/limonocode/grok-builder-skills/tree/main/examples/wordstat-grok)
- **Yametrika Bulk** is my MIT-licensed CLI for creating Yandex Metrica counters from CSV with a dry run and an audit log. [Yametrika Bulk](https://github.com/limonocode/yametrika-bulk)
