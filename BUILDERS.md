# Grok in a voice turn

I built this self-hosted template after operating Big Umnik, a voice assistant for Yandex Alice. A speaker needs to answer within a short turn. I wanted another developer to be able to reproduce what the listener hears when Grok is fast, and what happens when the same integration runs out of time.

I led development of Big Umnik. Our June 21, 2026 product snapshot recorded **5,506 cumulative skill requests** and **188 distinct user IDs**. On July 8 the deployment dashboard recorded **4,960 model calls during the preceding week**, with Grok 4.20 in use. These are owner-reported figures from the earlier product. I released this reusable template in December.

## Run the public example

The offline demo sends fictional Alice webhook requests through the Flask application. A completed provider reply reaches the listener. A deliberately delayed reply triggers the local fallback, and the journal records the eventual provider outcome separately. The demo uses a temporary SQLite database and a simulated provider. The comparison in CI uses the checked-in transcript. [Demo output](examples/offline-dialogue.txt) · [Demo source](demo.py) · [CI](https://github.com/limonocode/alice-grok-selfhost/actions/workflows/test.yml)

## Where Grok contributed

- **Runtime.** With an owner-provided key, the skill sends the current utterance and the compiled system instructions to the xAI Responses API. The owner controls the model and daily limit. The runtime has two provider slots and waits up to 2.25 seconds on each admitted voice turn. [Provider](provider.py) · [Voice handler](skill.py)
- **Development.** On December 9, 2026, I used the xAI API with `grok-4.20-0309-non-reasoning` to review token-usage parsing. Grok suggested extracting a helper. I adapted it so that malformed optional usage fields preserve the answer and added regression tests. The saved API receipt reports 725 total tokens for this development call. [Implementation at the original commit](https://github.com/limonocode/alice-grok-selfhost/blob/45c150cd388728b722d639db542281bf53f307a3/provider.py) · [Original regression tests](https://github.com/limonocode/alice-grok-selfhost/blob/45c150cd388728b722d639db542281bf53f307a3/tests/test_diagnostics.py)
- **Live integration check.** In a separate lab I tested three persona configurations across two skills and compared the prompt preview with the instructions sent to Grok. Three scripted sessions on December 9 produced seven recorded model calls. All seven returned HTTP 200 on `grok-4.20-0309-non-reasoning`. They used 6,309 tokens in total. Call durations recorded by the lab ranged from 634 to 2,266 ms. The CSV groups calls by scripted session and includes only model, timing, HTTP status and token counts. These timings cover individual model calls in the lab. Measuring end-to-end voice latency is part of the next experiment. [Seven recorded calls](examples/live-lab-calls.csv)

## Next experiment

With access through Grok for Builders, I would run two available Grok models against the same 50 synthetic voice scenarios. For each model I would publish the model ID, run date, turn count, fraction of substantive answers before the deadline, p95 webhook latency and provider-reported token usage. The report would include the fallback rate and estimated cost per completed answer, counting usage from late calls. A few representative transcripts would show exactly where a model comparison changes what a listener hears.

The English scenario set and scoring script are available now. They let a reviewer inspect the cases, the success criteria and how late attempts will count toward cost. [Benchmark and 50 scenarios](https://github.com/limonocode/grok-builder-skills/tree/main/benchmarks/voice-deadline)

## Related work

- **Limonchela Reader** extracts an article, asks Grok to write a spoken briefing and can generate an MP3 with Grok Voice. The repository includes an English article and its recorded narration. [Limonchela Reader](https://github.com/limonocode/limonchela-reader)
- **Grok Builder Skills** publishes workflows adapted from my Grok Bot practice. Alice Voice QA includes a dialogue checker, eleven fictional turns and a failing report. [Grok Builder Skills](https://github.com/limonocode/grok-builder-skills)
- **Grok and Wordstat** records a real Grok tool call that obtained a cost quote from a running MCP service with the paid lookup disabled. [Wordstat trace](https://github.com/limonocode/grok-builder-skills/tree/main/examples/wordstat-grok)
- **Yametrika Bulk** is my MIT-licensed CLI for creating Yandex Metrica counters from CSV with a dry run and an audit log. [Yametrika Bulk](https://github.com/limonocode/yametrika-bulk)
