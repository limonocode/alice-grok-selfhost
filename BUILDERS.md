# Alice Grok Selfhost

This is a deployable Russian-language voice skill for Yandex Alice. An owner runs it on their server, edits the character and family settings, and can connect a Grok API key for open-ended replies. The skill falls back to local voice commands when an answer misses the voice deadline. Local facts, transcripts and diagnostics use SQLite.

## Where Grok is used

- [provider.py](provider.py) calls the xAI Responses API with the current utterance and compiled system instructions. This server sends neither stored profiles nor earlier turns to xAI.
- [skill.py](skill.py) handles the voice deadline, bounded provider concurrency and fallback. [storage.py](storage.py) records call results, model, latency, HTTP status and token counts. Prompt and response capture is opt-in.
- During development, a real `grok-4.20-0309-non-reasoning` call on 9 December 2026 proposed extracting token count normalization into a separate function. I incorporated that structure, added validation for malformed optional fields, and added [regression tests](tests/test_diagnostics.py). The development request contained only a small source excerpt.
- The private lab exercised Grok with fictional conversations across two skills and three assistant personas. It verified that the stable System in actual calls matched the editor preview. The public package intentionally uses synthetic data for reproduction.

## Try it

Run `python3 demo.py` after installing the requirements. The script runs keyless voice commands and a mock Grok call, inspects the saved diagnostics and removes the demo profile. To test real model inference, add your own xAI key in the owner panel and enable Grok.

For the next phase I want to compare Grok models on 50 reproducible Russian voice dialogues. I would report the share of turns that get a substantive answer before the voice deadline, latency percentiles, and tokens per completed turn. I would publish the scenarios and aggregated metrics without storing real user transcripts in the benchmark.
