# Phase 3 — Fix and Proof (Hours 6–8)

> Read `00-PROJECT-CONTEXT.md` first. Uses the verdict and agent results from Phase 2.

## Goal
One click produces a rewritten listing that fixes the listing-side problems, contains **no unsupported claims**, and shows a **measured projected score** from re-running the agents.

## Backend tasks

### 1. Fixer
Input: `ProductSnapshot`, verdict reasons where `fixable_by = listing`, the 6 **train** persona queries, the winners' titles and bullets (reference only — never copy text), and the seller's USP.

Output (`ListingFix`), via Gemini Flash with response schema:
- **Title:** category word + key spec + main use case, in the order buyers search.
- **5 bullets:** each starts with the benefit, then the spec that proves it.
- **Attributes:** specs the winners state that the seller is missing — filled **only** from product data or USP; unknown values go to `questions_for_seller`, never guessed.
- **Search terms:** from the persona queries the product lost.
- **Advice cards** for `business` / `ads` causes (price gap, review gap, Prime, Amazon's Choice, sponsored winners). The fixer never changes price itself.

Rules in the prompt and enforced after:
- No competitor brand names.
- No "best", "No. 1", "#1" or rankings without evidence.
- No health, medical or safety claims.

### 2. Claim verifier
- Second LLM call (different provider from the fixer when possible) splits the rewrite into atomic claims and maps each to a source: a snapshot field or the USP.
- Any claim without a source is **removed** from the rewrite and added to `removed_claims` for the seller to confirm.
- Run the banned-words check in code as well.

### 3. Re-run (proof)
- Build a "fixed" copy of the seller's product: snapshot with the new title, bullets and attributes. Competitors stay **exactly** as fetched (cached).
- **Discovery (D) is NOT re-estimated.** We cannot know where Amazon would rank an unpublished listing, so D stays at its live value, and the UI says so.
- For each of the 8 personas, run a real **head-to-head decision**: the same agent, same persona, choosing between its own real top 3 (cached, exactly as fetched) and the fixed listing. This is an actual LLM agent decision on real data, not a formula.
- Recompute S (fixed listing in the agent's new top 3) and P (agent picks it) from those decisions. Keep D and R (real-AI) at their live values — they change only after the seller publishes, and the watchdog measures that.
- Mark rates `projected = true`. Report held-out persona results separately; **held-out gains are the headline number**.
- Save to `fixes` and `agent_runs` with `phase = after`.

### 4. Endpoints
- `POST /audits/{id}/fix` → starts fixer + verifier + re-run; SSE events `fix_ready`, `rerun_step`, `rerun_done`.
- `GET /audits/{id}/fix` → fix, removed claims, questions, advice, before/after rates.
- `POST /audits/{id}/fix/accept` → body: list of accepted changes; saves `accepted_changes`.

## Frontend tasks
1. **Fix screen** (`/audits/[id]/fix`):
   - "Generate fix" button with live progress (writing → verifying → re-running buyers).
   - Side-by-side diff: current vs proposed title and bullets, changes highlighted; accept/reject per change.
   - "Needs your confirmation" panel: removed claims + questions for the seller.
   - Advice cards for business/ads causes.
   - Before/after: score and each rate, clearly labelled **Projected**; held-out buyers shown as the main result.
   - "Copy listing" button that copies accepted text for pasting into Seller Central.
2. Link from each Results reason card to the related change on the Fix screen.

## Out of scope
Pushing changes to Amazon (we never touch the seller's Amazon account).

## Acceptance checks
- [ ] Fix generated for 3 real products.
- [ ] Zero unsupported claims remain after the verifier (manual spot check).
- [ ] No competitor brand names or banned superlatives in any output.
- [ ] Re-run uses the same personas and cached competitors; projected rates shown separately from live ones.
- [ ] Discovery and real-AI rates are unchanged in the projection and labelled "updates after you publish".
- [ ] Held-out result displayed and stored.
- [ ] Accept/reject state saved and copy button outputs only accepted text.

## Handoff to Phase 4
Complete audit → results → fix loop works on real products.
