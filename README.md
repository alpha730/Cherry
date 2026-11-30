# Cherry — Project Bundle

Cherry shows Indian online sellers whether AI shopping agents pick their product, why not, and fixes the listing until they do. Built for the Scrapingdog "Build With Web Data" hackathon.

## What's in this folder

| Folder | Contents | Use it for |
|---|---|---|
| `plans/` | `Plan-v2-Judging-Criteria` (.md and .docx with diagrams), `Plan-v1-Technical-Spec.md` | v2 = what we pitch and why; v1 = detailed technical reference |
| `specs/` | `00-PROJECT-CONTEXT.md`, `PITCH-AND-JUDGING.md`, `PHASE-0` to `PHASE-5` | Give coding agents `00-PROJECT-CONTEXT.md` + the phase file they are building |
| `designs/` | 6 UI screens (`.dc.html`) + `canvas.json` | Design source. They render only in the design canvas (link below), not when opened directly in a browser. Values in them are sample data — never copy them into code. |

## Live links (always the latest version)

- Plan v2 (judging criteria): https://claude.ai/artifact/HipvUzhe5yd7fu4gZTLpJ8
- Technical spec (plan v1): https://claude.ai/artifact/7vJtqfosE5j34p2dczJ8Pj
- UI designs: https://claude.ai/artifact/4ibxTqc4LqwUM8j1H1EUaB
- Hackathon page: https://luma.com/krhgootf

## Ground rules (from the specs)

1. Real data only — no mock data, no hardcoded products or values.
2. Scrapingdog is the only source of web data.
3. Free-tier LLM APIs only (Groq, Gemini).
4. 12-hour build, 6 phases, each with a gate.
5. Run `verify_apis.py` (Phase 0) first to confirm real API field names.
