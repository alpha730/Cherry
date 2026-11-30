# Cherry — Pitch and Judging Plan

> For the pitch owner and every builder. Each feature exists to score on one of these criteria.

## Scorecard
| Criterion | Our answer | What judges see |
|---|---|---|
| Problem identification | AI agents now shop and pay for Indians; small sellers can't see whether those agents pick them | Real ChatGPT answer for a seller's category that never names their product |
| Workable | Any real Amazon.in link → full audit in ~3 min, on free tiers | A judge's own product link, audited live |
| Approach | 8 simulated buyers anchored to 16 real AI answers; every number traceable; every claim verified | Live agent cards, evidence on every reason |
| Pros and cons | Limits stated up front, each with a handling | One honest slide |
| Solution | Score, reasons, rewritten listing, measured projected gain | 22 → 58 projected, held-out buyers shown separately |
| Target audience | Small D2C brands and marketplace sellers; agencies serving them | Free audit, ₹999/month monitoring |
| Benefit | Sellers see losses they couldn't see, and get the exact fix | "Not found for '750 watt' searches" → new title |
| Future | More marketplaces, Hindi WhatsApp alerts, agent-ready feeds | Roadmap slide |
| Best use of Scrapingdog | 6 APIs in one pipeline, incl. Scrapingdog auditing AI assistants themselves | Live credit meter + API trail behind every number |

## 1. Problem
**Statement:** AI shopping agents are becoming India's new storefront, and small online sellers have no way to know whether those agents pick their products, why they lose, or what to fix.

**Evidence:**
- 59% of Indian digital buyers use AI as an online shopping tool — eMarketer, citing a Feb 2026 DHL survey: https://www.emarketer.com/content/data-drop-4-charts-on-ai-commerce-india
- Razorpay + NPCI announced Agentic Payments for Claude on 20 Feb 2026: https://razorpay.com/blog/agentic-payments-and-npci/
- OpenAI + Pine Labs announced agentic commerce on 19 Feb 2026: https://ai.icai.org/articles_details.php?id=330
- Brand managers worry whether AI shopping agents will choose their products — Inc42: https://inc42.com/?p=560701

**Gap:** AI-visibility tools exist for large brands; India's small sellers have nothing.
**Why now:** once agents pay as well as pick, being skipped = a lost order.

## 2. Solution and approach
1. Paste a link → 2. 8 AI buyers shop live → 3. Real ChatGPT + AI Mode asked the same queries → 4. Score + funnel + top 3 reasons → 5. Fix + verified claims + projected re-run → 6. Daily watch.

**Three rules:** real data only · every number traceable · no invented claims.
**Why simulated buyers + real AI:** real AI shows *what* it recommends; simulated buyers show *why*, on the same live data, and let us test a fix before publishing.

## 3. Best use of Scrapingdog
| API | Credits | Use | Why it stands out |
|---|---|---|---|
| Amazon Product | 1 | Seller + candidate details | Shared cache across 8 agents |
| Amazon Search | 1 | What each buyer finds, organic position | Discovery measured, not guessed |
| Google Shopping | 10 | Prices beyond Amazon | Real market price position |
| ChatGPT Scraper | 10 | Real ChatGPT answer per query | Web data used to audit AI itself |
| Google AI Mode | 10 | Real Google AI answer + sources | Second real-AI ground truth |
| Web Scraping | 1+ | Resolve short amzn.in links | Every request stays inside Scrapingdog |

**On stage:** real-AI audit (16 answers) · API trail (click any number → its Scrapingdog call) · live credit meter (~270/audit + cache savings) · Scrapingdog-only rule.

## 4. Target audience and benefit
| Who | Pain | What Cherry gives | Pays |
|---|---|---|---|
| Small D2C brands, marketplace sellers (primary) | Invisible to AI agents, no reason why | Score, 3 reasons, ready-to-paste listing | Free audit; ₹999/month monitoring |
| E-commerce agencies | Can't report AI visibility | History, alerts, shareable report | Per client product |
| Category teams at larger sellers | Manual checks | Daily real-AI checks at known cost | Volume monitoring |

| Before | After |
|---|---|
| "Sales are down", no reason | "3 of 8 AI buyers never found you for '750 watt'" |
| Guessing listing changes | Rewritten listing, verified claims only |
| No idea what ChatGPT says | Actual ChatGPT + AI Mode answers |
| Changes without proof | Projected score before, live trend after |

## 5. Pros and cons
| Pros | Cons → handling |
|---|---|
| Works on any real product | Amazon.in only → Flipkart next via Scrapingdog |
| Anchored to real AI answers | Simulated buyers ≠ real buyers → report agreement with real AI |
| Every reason backed by numbers | Projected ≠ live → labelled projected; watchdog tracks after publish |
| Verified claims only | Reviews API unavailable → reviews from product page |
| Free tiers, cost shown | Rate limits → rate limiter queues calls; auto-switch Groq ↔ Gemini |
| Read-only, never touches Amazon account | Seller pastes fix manually → one-click copy |

## 6. Future
Flipkart + Meesho · Hindi/Hinglish + WhatsApp alerts · agent-ready product feeds (as agents pay via Razorpay / Pine Labs rails) · category intelligence · agency white-label.

## 7. The 2-minute story
| Time | Beat | Say | Screen |
|---|---|---|---|
| 0:00–0:15 | Hook | "This February, AI in India started paying for what it buys. So when an AI agent shops for a mixer grinder under ₹2,000, does it pick yours? No small seller in India can answer that today." | Landing |
| 0:15–0:35 | Problem | "59% of Indian online buyers already shop with AI. Big brands have tools to track AI visibility. Lakhs of small sellers have nothing; they lose sales and never learn why." **Start the audit.** | Real ChatGPT answer, seller absent |
| 0:35–1:00 | Approach | "Real data only. Eight AI buyers, each with a budget and priorities, shop live through Scrapingdog. We also ask the real ChatGPT and Google AI Mode the same questions." | Live agent cards |
| 1:00–1:30 | Solution | "Score 22: picked by 1 of 8. Why: the title misses '750 watt', and the price is ₹420 above the median. One click rewrites the listing, checks every claim, re-runs the buyers: projected 58." | Results → Fix |
| 1:30–1:45 | Pros/cons | "Every number links to the Scrapingdog call behind it. Projected scores are labelled projected; the real-AI score moves only after the seller publishes." | API trail, credit meter |
| 1:45–2:00 | Audience, future | "For small sellers and the agencies behind them: free audit, ₹999 a month to monitor. Next: Flipkart, Hindi alerts on WhatsApp. As agents start paying, being picked is being paid." | Dashboard, roadmap |

Numbers in the script are examples — replace with the live run's real numbers.

## 8. Likely judge questions
| Question | Answer |
|---|---|
| Are simulated buyers realistic? | We compare their picks with what real ChatGPT/AI Mode name, and leaders outscore small sellers in our test set |
| Can't sellers just ask ChatGPT? | One answer vs 16 real answers + 8 buyers + reasons + a fix |
| Is the projected gain real? | Re-run of the same buyers on cached real data; labelled projected; live tracked after publish |
| Cost per audit? | ~270 Scrapingdog credits on free-tier LLMs, shown per audit |
| Why pay ₹999/month? | Skipped listings lose orders sellers never see; monitoring shows and fixes it daily |
