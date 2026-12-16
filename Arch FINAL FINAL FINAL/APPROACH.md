# Approach Document

**PDF Generation Micro-service for an ERP**
Diagram: `pdf-service-architecture.html` (also `.drawio`) in this folder. Page 1 is the architecture, page 2 covers the hard parts (C1–C6, capacity math, risks), and page 3 is the Download Tray UX.

> **The design at a glance.** Django never renders and never waits. It freezes the data and hands it off in about 100 ms. A serverless PDF service on AWS Mumbai renders with Puppeteer on Lambda, split into three isolated lanes:
> - **Interactive** (single PDFs): direct invoke, 80 in parallel, kept warm.
> - **Batch** (bulk, from SQS): 70 in parallel, about 1,400 PDFs/min.
> - **Heavy** (documents of 450+ rows, and any crash): 4 GB, its own queue, 20 in parallel.
>
> Single PDFs reach the browser through a long-poll that is checked every 100 ms, which gives a p95 of about 3.6 s against the 5 s target. Bulk batches render only from one frozen T0 snapshot in S3, and the tray builds the ZIP in the browser one file at a time.
>
> Every PDF is hashed after stamping, stored under S3 Object Lock for 8 years, and chained into a daily digest that is emailed to compliance. Cost is about **$46/month, ≈ ₹5,270 at ₹97/$ including 18% GST**, which is 42% of the ₹12,500 budget. A spend kill-switch and AWS Budgets alerts cap the damage from runaway bugs.

---

## 1. Initial Understanding
> Before using any AI tools or doing research, what was your initial read of this problem? What did you think the hard parts were?

> ✏️ *Draft. This section asks for **your own** read before using AI, so rewrite it in your own words and keep only what you actually thought at the start.*

My first read was that this is not a "render a PDF" problem. It's a **burst, isolation and trust** problem:

1. **The 5-second single download versus a 2–3 s render.** Two-thirds of the budget is gone before anything else happens, so every other hop (Django, API, queue, polling, download) has to be tiny. A queue in front of single PDFs, or 2 s polling, could break the target on its own.
2. **The existing Django box is fragile.** One r6i.large with about 5 sync workers can't render, and can't even *wait* for renders, at 1,000/min. Waiting 2.5 s per request would need about 42 workers. Whatever I build must keep Django's time per click near 100 ms.
3. **Peak versus average.** 1,000 singles/min plus up to 1,000 bulk PDFs/min, but only about 30k PDFs a month. Provisioning always-on capacity for the peak blows the ₹12,500 budget about 10×. Something has to scale from near-zero to about 100 renders in seconds.
4. **Big tables crash Chromium.** 500+ line items cause OOM. That has to be handled before the crash (route big documents differently) and after it (retry somewhere with more memory), because an OOM kills the whole process.
5. **The stale-data incident** (PDF #87 rendered about 3 min later showed newer data). The current system reads the live database per PDF, one after another. A batch must be one moment in time.
6. **Flaky SME internet.** A 50-PDF ZIP is 5–50 MB, and one drop restarts it. Downloads must be resumable at file granularity.
7. **Tamper evidence "without overcomplicating"**: prove a PDF wasn't modified, without blockchain or HSMs, on a tiny budget.

---

## 2. Assumptions & Clarifying Questions
> List any assumptions you made. In a real scenario, what questions would you ask the product team or engineering lead before starting?

### 2.1 Assumptions (and what changes if each is wrong)

| # | Assumption | If it's wrong |
|---|---|---|
| A1 | Region is AWS **ap-south-1 (Mumbai)**, and data stays in India. Django already runs there on EC2 r6i.large (2 vCPU, 16 GB, ~5 Gunicorn sync workers), with PostgreSQL on RDS db.r6i.large and Redis as a cache. | If Django is outside AWS, the S3 snapshot upload and API calls go over the internet. That means a little more latency (~50–150 ms) and possibly egress cost. The design still works. |
| A2 | The **1,000/min peaks are short bursts** (month-end, before GSTR-1 on the 11th). **30k/month is the cost basis.** 1,000/min sustained for an hour would be 60k PDFs, twice the monthly volume, so peaks can't be long. | If peaks are long or platform-wide (many customers), the cost scales with volume. At about ₹0.02–0.03 per extra PDF all-in, the budget holds roughly 220–360k PDFs/month (7–12× today). Capacity scales anyway (lane caps, quota ≥ 500). |
| A3 | **2–3 s render and ~400 MB** hold on a 2 GB Lambda (≈ 1.16 vCPU) with a warm Chromium. | This is the biggest risk. If renders take 3.5 s, the single lane still holds (0.45% of clicks find all 80 busy). The bulk lane drops to 1,200/min (83% busy, still drains). At 4 s+, go to 3 GB, which costs more and needs the kill-switch trigger at 10 min. **Benchmark first.** |
| A4 | **The 5 s target means p95 from click to the download starting, for normal documents** (< 450 rows). Large documents get an honest "about 15 s" message instead. | If the business needs 5 s for every document, large ones need more parallelism per document (render chunks in parallel), which adds cost and complexity. |
| A5 | **PDFs are 100 KB–1 MB, about 200 KB typical.** About **3% of documents have 450+ rows.** | Sizes drive storage and egress (both small). If far more than 3% are large, the heavy lane (20 slots) needs a bigger cap. At 3% it is 50–75% busy at peak. |
| A6 | Multi-tenant: many SME customers share the service, so per-customer limits and fairness matter. | With a single tenant, the per-customer limits are harmless and simply never trigger. |
| A7 | **The ₹12,500 budget is the AWS bill including 18% GST**, for one environment (production). The rupee is about ₹93/$; I use **₹97/$** to be cautious. | If GST can be claimed back as input credit, there is about 18% more headroom. A staging copy with pre-warm would add about $31 unless pre-warm is off there. |
| A8 | **Retention is 8 years**, covering GST's "72 months from the annual-return due date" (CGST Act s.36), and the archive must be WORM. | Due dates get extended (FY 2017-18's moved to early 2020), so a fixed 8 years can expire early. This is a known gap (§6). |
| A9 | Modern browsers (Web Crypto, fetch, localStorage). Users may be on 512 kbps–2 Mbps links. | Very old browsers can't build the ZIP locally. Fallback: download files individually. |
| A10 | Only AWS-managed services. No third-party PDF APIs. Renderers run with no network and JavaScript off. | — |

### 2.2 Questions I'd ask before starting

**Product / business**
1. Is the 5 s target p95 or p99? Is it measured to *download starting* or *file saved*? Does it apply to 500-row purchase orders too?
2. What is the real distribution of documents by row count and file size? How many have 450+ rows?
3. What does a peak look like: how long, how often, and is it one big customer or many at once?
4. Is the 30k/month one customer or the whole platform? Will volume grow 10× in a year?
5. For bulk, is the tray enough, or do users expect an email/WhatsApp "your batch is ready" when they close the tab? Must a batch survive the browser closing?
6. Are these GST **e-invoices** (IRN + signed QR from the IRP)? Must the PDFs be digitally signed (PAdES / Adobe "unmodified" tick)?

**Compliance / legal**

7. Is retention exactly GST's 72 months, or longer (Companies Act 8 years, income-tax cases)? Do we need legal holds for audits or disputes?
8. Do PDFs contain personal data covered by the DPDP Act, and how do deletion requests interact with WORM storage?
9. Who verifies PDFs: auditors, customers, tax officers? What evidence do they accept?

**Engineering**

10. How many Gunicorn workers does Django run, and how busy are they at month-end already? Can we add 2 endpoints and 2 IAM permissions?
11. What is the account's current Lambda concurrency quota? Are there org policies (SCPs) blocking Object Lock or Lambda?
12. Who edits templates, how often, and do they need versioning and audit? Which languages and scripts (Hindi, Tamil, the ₹ sign)?
13. Is the account's free 100 GB/month of data transfer out already used by the monolith?
14. Who is on call, and where should alarms go?

---

## 3. Capacity Planning & Math
> Show your calculations. How did you arrive at your resource requirements? Consider: memory, CPU, storage, network bandwidth, queue depth.

All numbers use Little's Law: **in flight = arrival rate × time per render**. The inputs come from the brief: 1,000 singles/min, 5–10 bulk/min × ≤ 100, 2–3 s and ~400 MB per render, 100 KB–1 MB per PDF, 30k PDFs/month.

### 3.1 Load
| Quantity | Math | Result |
|---|---|---|
| Single peak | 1,000/min ÷ 60 | **16.7/s** |
| Bulk peak | 10 batches/min × 100 | **1,000 PDFs/min** (16.7/s) |
| Combined worst case | 16.7 + 16.7 | **~33/s ≈ 2,000 PDFs/min** |
| Monthly average | 30,000 ÷ (22 days × 10 office h × 60) | **≈ 2–3 PDFs/min**, so peak/average ≈ **400×** |
| Render-hours per month | 30,000 × 2.5 s ÷ 3,600 | **≈ 21 h**. An always-on render slot would be ~3% used. |
| Is 1,000/min all day possible? | 1,000 × 60 × 10 h × 22 days | ~13M/month, ~400× the monthly volume and far over budget. **Peaks must be short bursts.** |

### 3.2 Why Django can't render or wait
- If Django waited for each render: 16.7/s × 2.5 s = **42 workers busy**, against **~5** on a 2-vCPU box (2 × 2 + 1). The whole ERP would stop.
- With the hand-off (one DB read in a transaction, then a POST): 16.7/s × 0.1 s = **1.7 of 5 workers** at peak. That's about **30× less time** holding a worker.
- Bulk: 10 batches/min × (one REPEATABLE READ snapshot transaction + one S3 PUT of a few MB, ~0.5 s) ≈ **0.1 workers**.
- RDS: about 17 short read transactions per second at peak, plus 10 snapshot transactions a minute. Renderers **never** touch RDS, so there are no new DB connections and no VPC or NAT Gateway for Lambda. A NAT Gateway alone would cost about $41/month.

### 3.3 Single-PDF lane: interactive renderer, 80 reserved, direct invoke
| Render time | In flight = 16.7/s × t | Load on 80 slots | Chance a click finds all 80 busy (Erlang C) |
|---|---|---|---|
| 2.5 s | 42 | 52% | ≈ 0% |
| 3.0 s | 50 | 62% | 0.006% |
| 3.5 s | 58 | 73% | **0.45%** |

- With the original 60 slots, a 3–3.5 s render would delay 12–76% of clicks. That's why the lane is 80.
- A click that does find all 80 busy isn't lost. The async invoke waits in Lambda's internal queue, with a max event age of 60 s.
- **Cold starts:** pre-warm 2 sandboxes 09:00–21:00 IST Mon–Sat, and 1 at all other hours. In quiet hours, one warm sandbox at about 1.6 clicks/min is busy ~7% of the time, so the second one matters. Modelled, cold starts hit **≈ 0.2–0.3% of quiet-hour clicks**. A burst from idle cold-starts each new slot once, ≈ 0.7% of renders in a 15-min burst.

**Latency budget for one warm single PDF (ms):**

| Hop | p50 | p95 |
|---|---|---|
| Click → Django reads the invoice (1 txn) → POST to the PDF API | 100 | 150 |
| API Gateway + API Lambda validate, check the render cache, async-invoke | 50 | 100 |
| Lambda async pickup | 50 | 200 |
| Render (warm Chromium) | 2,500 | 3,000 |
| PUT PDF + SHA-256 to S3, update DynamoDB | 100 | 200 |
| Long-poll notices "ready" (checked every 100 ms) | 50 | 100 |
| Response + browser starts the download from S3 (signed URL) | 150 | 350 |
| **Total** | **≈ 3.0 s** | **≈ 3.6 s** (statistical) · **4.1 s** if every hop is slow at once |

- The original 2 s polling alone added ~1 s at p50 and ~1.9 s at p95, which put p95 at about 5.1 s and failed the target. The long-poll fixes that.
- A cold start (1.5–3 s for a Chromium container) would push p95 past 5 s. That's why pre-warm exists.

**Cold starts, in numbers.** A cold renderer has to start the container and launch Chromium (≈ 2–5 s) before the 2–3 s render, so that click waits **≈ 5–8 s** and misses the target. Cold starts happen in two situations:

| Situation | How often (modelled) | Effect |
|---|---|---|
| Quiet hours: every warm sandbox is busy when a click arrives (Erlang B, 2.5 s renders) | With 2 warm at 1.6 clicks/min: **0.2%**. With 1 warm at night at 0.3 clicks/min: **1.2%**. (1 warm at 1.6/min would be 6.3%, which is why daytime has 2.) | A handful of clicks a day wait 5–8 s |
| A burst from idle (month-end) | Concurrency jumps from ~0 to ~50 within a minute, and each new sandbox cold-starts once: **~48 cold starts ≈ 4.8% of the first minute, 0.3% of a 15-min burst** | The first minute of a burst is at the edge of p95. After that, sandboxes stay warm. |

A sandbox that has just served a click stays warm for several minutes, so real cold-start rates are lower than this model.

**Should the warm pool be 10 instead of 2?** Each warm 2 GB sandbox costs $0.015/GB-h × 2 GB = **$0.03 per hour**.

| Option | Pre-warm $/month | Total $/month | ₹ incl. GST | Verdict |
|---|---|---|---|---|
| **Now:** 2 (09–21 Mon–Sat, 312 h) + 1 (other 418 h) | $31 | $46 | ₹5,270 | Quiet hours covered; the start of a burst isn't |
| 10 in office hours + 1 otherwise | $106 | $121 | ₹13,840 | **Over the ₹12,500 budget**, and still ~40 cold starts per burst |
| 10 all the time | $219 | $234 | ₹26,750 | Far over budget |
| Now + 10 on 6 known peak days (72 h) | $49 | $63 | ₹7,240 | In budget, but only trims a burst from 48 to 40 cold starts |
| Now + **~50 warm for ~9 h of known peak windows** (e.g. month-end, the 10th–11th mornings) | $44 | $59 | ₹6,750 | In budget, **and removes burst cold starts**, if the peaks are predictable |

10 warm doesn't fix the real problem. A burst needs about 50 warm sandboxes, not 10, and 2 already covers quiet hours (0.2%). The lever that works is a short, scheduled boost sized to the peak, which needs the peak calendar from the product team (§2.2, question 3). It's an option, not yet in the diagram.
- **Large documents (450+ rows)** take ≈ 2–3 s per 200-row chunk. 1,000 rows is about 10–15 s, and the toast says so up front.

### 3.4 Bulk lane: batch renderer, 70 in parallel, from SQS
| Render time | In flight at 1,000/min | Capacity = 70 ÷ t | Busy | Chance a doc waits |
|---|---|---|---|---|
| 3.0 s | 50 | **1,400/min** | 71% | 0.48% |
| 3.5 s | 58 | 1,200/min | 83% | 9.4% (still drains) |

- With the original 40 slots: 40 ÷ 2.5 s = 960/min, against 1,000/min arriving. **The backlog grows for the whole peak and never drains.**
- **"Reasonable" completion, defined:**
  - The first file is ready in about 3–5 s.
  - A lone 100-PDF batch finishes in ≈ ⌈100/70⌉ = 2 waves × 3 s ≈ **6 s** (≈ 9 s with cold starts).
  - At full peak, p95 is **≤ 1.5 min** (the tray example shows 1 min 12 s).
- **Queue depth:** worst case is 10 batches landing at once = 1,000 messages. They drain at 1,400/min in about **43 s**, under the 60 s queue-age alarm. Each message is a pointer (a few hundred bytes), not the data.
- **Fairness:** a fair queue (group = customer), plus per-customer caps of ≤ 300 single PDFs/min and ≤ 3 batches at once. One customer at the cap uses < 20% of the single lane (80 slots ÷ 3 s ≈ 1,600/min).

### 3.5 Heavy lane: 4 GB, 20 in parallel, its own SQS queue
- **Traffic:** 3% of the combined 2,000/min = 60/min = 1/s. At 10–15 s each, that's **10–15 in flight**, so 20 slots are 50–75% busy. Crash retries from the other lanes add a little.
- **Memory:** 200-row chunks are rendered one at a time and merged with pdf-lib, so peak memory stays flat instead of growing with the table. 4 GB gives headroom and ~2.3 vCPU.
- **Retries and timeouts:**
  - Retries use smaller chunks (200 → 100 → 50). After 3 tries the document goes to the DLQ, "Mark failed" sets it to Failed, and it counts toward the batch finishing.
  - Function timeout 120 s. The SQS visibility timeout should be ≥ 6× that (720 s), so a slow render isn't delivered twice.
- **The 450-row threshold is a starting point.** Plot memory against rows (50 → 2,000) on the real template and set it from that curve.

### 3.6 Memory, CPU and Lambda concurrency at the combined peak
| Lane | In flight | Memory each | Allocated | Actually used (×400 MB) |
|---|---|---|---|---|
| Single | ~50 | 2 GB | 100 GB | 20 GB |
| Bulk | ~50 | 2 GB | 100 GB | 20 GB |
| Heavy | ~12 | 4 GB | 48 GB | ~5 GB |
| **Total** | **~112** | | **248 GB, ≈ 140 vCPU** | **~45 GB** |

- **Every render has its own sandbox**, so there's no shared box to run out of memory. One OOM can't take down its neighbours.
- **Lambda concurrency:** the renderers reserve 80 + 70 + 20 = **170**.
  - Long-poll API Lambdas held while browsers wait: 16.7/s × ~3 s ≈ **50**.
  - Small functions (Mark failed, kill-switch, digest, batch API): about 10.
  - AWS keeps at least 100 unreserved.
  - **Peak need is about 300. Ask AWS for ≥ 500 before launch.** New accounts often start far lower.
- **Why not a server fleet:**
  - Always-on capacity for the peak (~50 vCPU, 20 GB+) is c6i.12xlarge class, **≈ $1,450/month (~11× the budget)**.
  - One c6i.xlarge (~$125/month) manages about 100 PDFs/min, a tenth of the peak.
  - EC2/ECS autoscaling reacts in 60–90 s or more, which misses a 5 s target during a burst.

### 3.7 Storage
| Item | Math | Result |
|---|---|---|
| New PDFs per month | 30,000 × 0.1–1 MB (≈ 0.2 MB typical) | **3–30 GB** (≈ 6 GB) |
| Archive after 8 years | 30k × 12 × 8 = 2.88M PDFs × 0.1–1 MB | **288 GB – 2.9 TB** |
| Archive cost by year 8 | in Glacier Instant Retrieval at ≈ $0.005/GB-month | **$1.4–14/month** |
| Snapshots (work bucket) | per batch, gzipped JSON, a few MB; 30-day expiry | < 1 GB at any time |
| DynamoDB | status + counters + render cache + SHA-256 index, ~300 B/item × 2.9M items over 8 years | **< 1 GB** (inside the 25 GB free storage) |

- PDFs move to Glacier Instant Retrieval after **30 days**, with millisecond access and a fifth of the storage price.
- Two caveats on that tier:
  - It has a **128 KB minimum billable size**, and S3 lifecycle skips objects under 128 KB by default. The rule must include small files explicitly.
  - It has a 90-day minimum storage charge, which is irrelevant here because files are locked for 8 years.

### 3.8 Network bandwidth
- **Single downloads at peak:** 1,000/min × 0.1–1 MB = **1.7–17 MB/s** (13–133 Mbit/s) out of S3, which S3 absorbs easily.
- **Monthly egress:** 3–30 GB plus re-downloads. That's inside the 100 GB/month free tier, but **that tier is shared with the monolith** (see §8).
- **Bulk ZIP:** 100 × 0.1–1 MB = **10–100 MB**. At 2 Mbps that's 40–400 s. At 512 kbps it's **2.6–26 min**, which is why the ZIP is built in the browser from individual files.
  - The browser fetches 4 files at a time, retries each with backoff, and checks each SHA-256.
  - It uses STORE mode, because PDFs don't compress further.
  - A dropped connection costs one file (≤ 1 MB), not the whole ZIP.
  - The "50+ PDFs fail midway" failure point is 5–50 MB, so per-file resume is the fix.
- **Internal traffic:** Django → S3 snapshot upload (in-region, free) is 10/min × a few MB. Renderer → S3 is in-region and free.

### 3.9 Re-deriving the brief's own numbers
- **The staleness incident:** 87 PDFs in ~180 s ≈ 2.07 s each, which means they were rendered **one after another**, each reading the live DB. The T0 snapshot removes the time dependence. Parallelism (70) makes 100 documents take seconds, not minutes.
- **The budget:** "₹12,500 ≈ $150" implies ₹83/$. At ₹97/$ plus 18% GST, the pre-tax ceiling is **$109**. I design to that stricter number.

---

## 4. Design Decisions (minimum 3)
> For each major decision: alternatives considered, why this approach, what tradeoff is accepted.

### Decision 1: Serverless Puppeteer on Lambda (not a server fleet, not Django, not a third-party API)
**Alternatives considered:**
- Render inside Django (Celery or in-process)
- An always-on EC2/ECS fleet sized for the peak
- An autoscaling ECS/EC2 or Fargate fleet
- A third-party HTML-to-PDF API

**Chosen approach:** Puppeteer + Chromium in one Lambda container image, as three functions (lanes) with different memory and parallelism settings.

**Why:**
- The load is about 400× bursty.
- Lambda goes from near-zero to ~100 parallel renders in seconds and costs **≈ $3/month** for 30k renders (180,000 GB-s).
- Each render gets its own sandbox, so an OOM in one can't crash others. 500+ line items are a known crash case.
- A fleet sized for the peak would cost ~$1,450/month. A small autoscaling fleet reacts in minutes. Django can't spare the workers.
- A third-party API breaks "AWS-managed only" and sends invoices outside our account.

**Tradeoff accepted:**
- **Cold starts** for a heavy Chromium image. Paid for with pre-warm: 2 in the day, 1 at night, ≈ $31/month, the largest cost line.
- Account concurrency quotas need managing (ask for ≥ 500).
- More AWS lock-in, and container image builds to maintain (fonts, Chromium version).

### Decision 2: Three isolated lanes with hard caps (interactive 80 · batch 70 · heavy 20)
**Alternatives considered:**
- One shared queue and pool for everything
- A priority queue
- Two lanes (single and bulk) where big documents retry in place

**Chosen approach:**
- **Interactive** (single PDFs): direct invoke, 80 reserved, kept warm.
- **Batch:** SQS, max 70.
- **Heavy:** its own SQS queue, 4 GB, max 20. It takes documents of 450+ rows *and* any crash or timeout from the other two lanes.

**Why:**
- Bulk can never starve single clicks.
- A 500-row purchase order can't slow down or crash normal PDFs.
- An OOM kills the whole Lambda, so a retry in the same 2 GB sandbox can never work. Escalating to 4 GB can.
- Hard caps also bound the worst-case bill.
- 70 is the smallest bulk cap that drains the 1,000/min peak with margin (40 couldn't: 960/min).

**Tradeoff accepted:**
- Reserved slots shrink the account's shared pool, hence the quota request.
- Large documents miss the 3 s experience (~10–15 s, announced up front).
- More configuration: three functions, two queues, one DLQ.
- The 450-row threshold is a guess until the memory-vs-rows benchmark is run.

**Why single gets 80 slots and bulk 70, and why bulk has no warm sandboxes.** Both lanes see the same peak (≈ 1,000 PDFs/min, ≈ 50–58 in flight). The difference is what happens when a lane is full:
- **Single is time-sensitive and has no queue.** A user is watching a spinner with a 5 s budget. If every slot is busy, the request waits inside Lambda and eats that budget, so the lane needs headroom above the peak. At 3.5 s renders, the chance a click has to wait (Erlang C) is:

  | Slots | 60 | 70 | 80 | 90 |
  |---|---|---|---|---|
  | Chance a click waits | 76% | 9.4% | **0.45%** | 0.01% |

  80 is the smallest cap that keeps waits rare.
- **Bulk is throughput-sensitive and has a queue.** Nobody is waiting on one particular file. SQS absorbs bursts, and a document that waits a few seconds is invisible inside a batch that takes 6–90 s. The lane only has to drain the peak: 70 slots give 1,400/min against 1,000/min (71% busy). More slots wouldn't make anything users notice faster.
- **Caps don't change the rendering bill.** Lambda bills per render, not per slot. The caps exist to stop bulk taking the single lane's capacity, to bound runaway cost, and to fit the account's concurrency quota.
- **No warm sandboxes for bulk.** A cold start adds ~2–5 s once per sandbox, only to a batch's first wave. A 100-PDF batch goes from ≈ 6 s to ≈ 9–11 s, and bulk has no time target. Sandboxes then stay warm for the rest of the batch. Keeping even 10 bulk sandboxes warm in office hours would cost ≈ $94/month (all 70: ≈ $655), most or all of the budget, to save ~3 s on a one-minute job.

### Decision 3: Single PDFs use direct async invoke plus a long-poll (no queue, no 2 s polling, no WebSockets)
**Alternatives considered:**
- Put single PDFs on SQS too
- A synchronous HTTP request that waits for the PDF
- 2 s client polling (the original design)
- WebSockets or SSE

**Chosen approach:**
1. The PDF API (API Gateway + a small Lambda) checks the render cache and the row count.
2. It async-invokes the interactive renderer directly.
3. The browser calls `GET /jobs/:id/wait`, which waits up to 25 s, checks DynamoDB every 100 ms, and returns a 15-min signed URL the moment the PDF is ready.

Settings: async retries 0, max event age 60 s, on-failure → the heavy queue.

**Why:**
- This is the only way the 5 s p95 holds. 2 s polling alone added ~1.9 s at p95 (5.1 s total).
- A synchronous request ties up a connection and hits API Gateway's ~29 s timeout for big documents.
- WebSockets add infrastructure, and Django's sync workers can't hold streams.
- The failure destination means every single PDF ends as *Ready* or *Failed · Retry*. The spinner can't hang forever.

**Tradeoff accepted:**
- An API Lambda is held while each browser waits (~50 concurrent at peak, ≈ $0.2/month).
- 10 DynamoDB reads per second of waiting.
- The client must re-poll after 25 s.
- Bulk progress still uses 2 s polling (§Decision 6).

**How "same version already rendered" is checked (the render cache).**
1. **The key.** For every request, the PDF API computes:

   `cache_key = SHA-256(tenant · doc type · doc id · template version · SHA-256(canonical JSON payload))`

   - The **payload hash** is the data version. Django sends the full JSON every time (step 2), so any change to any field (an amount, a line item, an address, a currency setting) gives a new hash and a new key. "Canonical" JSON means sorted keys and fixed number formatting, so the same data always gives the same hash.
   - The **template version** is the published template at hand-off, stored on the job. A template change gives a new key.
2. **The lookup is one atomic write.** The API does a conditional DynamoDB `PutItem` on `cache_key` (`attribute_not_exists`):
   - **The write succeeds:** this is new. Create the job and invoke a renderer.
   - **The key exists and is Ready:** return the existing PDF's signed URL straight away. No render.
   - **The key exists and is Rendering** (a double-click, a retry): return the same job id. Nothing renders twice.
   - **The key exists and is Failed:** the user's Retry re-queues it.
3. **The PDF's S3 key comes from the cache key** (`pdfs/{tenant}/{doc}/{cache_key}.pdf`) and is written with `If-None-Match: *`. A second render of the same key can't overwrite or duplicate an archived PDF.
4. **How we prove it's implemented correctly**, before launch:
   - **Unit tests:** the same payload gives the same key. Changing any single field, the template version or the tenant gives a different key. Re-ordered JSON keys give the same key.
   - **A concurrency test:** 50 simultaneous identical POSTs produce exactly one render.
   - **An end-to-end test:** download; edit the invoice in Django; download again and get a new PDF with the new data; download again without changes and get the cached one.
   - **In production:** a cache hit-rate metric. A hit returns in ≈ 100–200 ms with no render.
5. **The one rule it relies on:** nothing printed on the PDF may come from outside the payload. For example, a "generated on" timestamp must come from the payload. Otherwise a cached PDF and a fresh render of the same data would differ.

### Decision 4: Freeze bulk data once at T0 and pass pointers (renderers never read the DB)
**Alternatives considered:**
- Renderers read Postgres live (the current behaviour, and the cause of the stale invoice)
- Send all data in the POST body
- Read through Redis

**Chosen approach:**
1. Django reads all N documents in **one REPEATABLE READ transaction at T0**, from Postgres and never from Redis.
2. It PUTs the gzipped snapshot straight to an **S3 work bucket** (no lock, 30-day expiry) and POSTs only the batch metadata.
3. Each SQS message is a pointer.
4. Renderers read only the snapshot. Retries reuse it.
5. Every PDF prints its data version. Edits after T0 show as "Changed since generation → Regenerate".

**Why:**
- A batch becomes one moment in time (C4).
- No DB load or connections from renderers, so no VPC and no NAT (≈ ₹3,500/month saved).
- 100 large documents could exceed API Gateway's 10 MB and Lambda's 6 MB request limits. S3 has no such limit.
- Snapshots are raw customer data, so they expire after 30 days instead of being locked for 8 years.

**Tradeoff accepted:**
- PDFs can be up to a few minutes "old" by design. That's flagged, never silent.
- Django needs one extra IAM permission (`s3:PutObject` on `snapshots/`) and a post-save hook.
- A batch retried after 30 days must be regenerated from the DB.

**How "Changed since generation" is detected.**
- Each document in the T0 snapshot carries its payload hash: the same data version the render cache uses. Every PDF prints a short version line.
- Django's `pdf_client` registers a **post-save hook** on invoices and purchase orders. It's additive; no existing code changes.
- After the database commit, the hook sends `POST /docs/:id/changed` with the new payload hash. It's fire-and-forget with a short timeout, so saving an invoice never waits on the PDF service.
- The PDF API looks up that document's PDFs from the last 30 days (a DynamoDB index on doc id). Where the stored hash differs, it marks them **Changed since generation**. The tray shows the banner and a Regenerate button, and a single PDF's toast does the same.
- So an edit made during a batch never mixes into it (the snapshot), and is never hidden (the flag).
- Cost ≈ ₹0: one tiny request per edit.

### Decision 5: Tamper evidence = SHA-256 + S3 Object Lock + a daily chained digest (no blockchain, no HSM)
**Alternatives considered:**
- A DynamoDB "append-only" ledger alone (the original)
- Blockchain or QLDB
- PAdES digital signatures on every PDF from day 1
- CloudHSM (≈ $1,000+/month, so ruled out)

**Chosen approach:**
1. Hash the **final bytes** (after the QR and "Page x of y" stamps).
2. Store the hash as the S3 checksum and in a DynamoDB **index**.
3. Keep PDFs in a separate **archive bucket** under Object Lock (Compliance, 8 years).
4. A **daily digest** Lambda (00:30 IST) chains the day's hashes with yesterday's digest, writes the result to the locked archive, and emails it to compliance.
5. The verify page hashes the PDF **in the browser** and sends only the hash and the doc ref from the QR. The invoice is never uploaded.

**Why:**
- DynamoDB rows can be overwritten by any role with write access. A locked, chained digest that also lives outside AWS (in email) can't be rewritten unnoticed.
- Hashing before stamping would make every check fail.
- Uploading invoices to verify them leaks data.
- Cost is ≈ ₹0. PAdES stays an option (≈ ₹150/month for a KMS key) if auditors want Adobe's tick.

**Tradeoff accepted:**
- Compliance-mode WORM can't be undone. A day-1 misconfiguration is stuck for 8 years (no Governance pilot, see §6).
- Tamper evidence is "proof by fingerprint", not a signature visible in a PDF reader.
- Someone must keep the digest emails.

**Tamper evidence, step by step.**
1. **At render time.** The renderer finishes the PDF: it merges the chunks, then stamps "Page x of y" and the QR code with the doc ref and a verify link. Only then does it compute `SHA-256(final bytes)`.
2. **Write once, then lock.**
   - It PUTs the file to the archive bucket with the SHA-256 as the S3 checksum. S3 recomputes the checksum and rejects the upload if they differ, so a corrupted upload can't be stored.
   - The PUT uses `If-None-Match: *`, so the key is never written twice.
   - Object Lock (Compliance mode) stops anyone deleting or changing that object version until its retain-until date, including the root account.
3. **The index.** DynamoDB stores doc ref → {S3 version id, SHA-256, data version, template version, time}. This is only for fast lookups. It's writable, so it isn't trusted on its own.
4. **The daily anchor.** At 00:30 IST the digest Lambda computes:

   `digest_d = SHA-256( digest_(d−1) ‖ sorted list of (doc ref, version id, SHA-256) created on day d )`

   It writes `digest_d` and the day's list to the locked archive, and emails `digest_d` to compliance. That's a copy outside AWS that nobody on the engineering side can edit.
5. **Verifying a PDF.**
   - The verify page computes the file's SHA-256 **in the browser** (Web Crypto).
   - The doc ref comes from the QR code, or the PDF's metadata, or is typed in.
   - Only the hash and the doc ref go to `POST /verify`. The PDF never leaves the user's machine.
   - The answer is **"Matches the original from 13 Dec 2026 · v7"** or **"Modified"**.
   - For an audit, compliance can check that answer independently: fetch the locked object, re-hash it, find it in that day's locked list, and recompute the chain against the emailed `digest_d`.

**What someone would have to do to pass off a modified PDF:**

| Attempt | Why it fails |
|---|---|
| Edit a downloaded PDF | Its SHA-256 changes and no longer matches the index → "Modified" |
| Replace the archived PDF in S3 | The locked version can't be deleted or changed. A new upload only adds a new version, and verification uses the version id recorded in the index and the digest. |
| Change the hash in DynamoDB to match a forged file | The forged hash isn't in that day's locked list, and the chain no longer matches the digest emailed to compliance |
| Rewrite a digest file | It's locked too. Changing one day also breaks every later day's chain, and the emailed copies. |

**What it doesn't prove:** that the data was right when the PDF was made. That's the T0 snapshot's job (Decision 4).

### Decision 6: Bulk UX = live per-file progress + a ZIP built in the browser (no server ZIP, polling not SSE)
**Alternatives considered:**
- A server-built ZIP (one big file)
- Splitting the server ZIP into parts
- SSE or WebSocket progress
- Email-only delivery

**Chosen approach:**
- A Drive-style tray shows "23 of 50 ready" with per-file status, failures first with Retry, and "Changed since generation" flags.
- It polls `GET /batches/{id}` every 2 s, with an ETag and a 304 when nothing changed. It slows to 5 s when the tab is hidden.
- The ZIP is assembled locally (client-zip, STORE mode) from individually fetched, SHA-checked files, 4 at a time with retries.
- The batch id is kept in localStorage, so the tray follows the user across full-page Django reloads.

**Why:**
- On a 512 kbps SME link a 50-PDF ZIP takes minutes. Per-file downloads mean a drop costs one file, not the batch (C3).
- No server compute or storage for ZIPs.
- Polling survives proxies and flaky links. 10 active batches is only 5 requests/s.

**Tradeoff accepted:**
- Progress lags by up to 2 s.
- Closing the tab means re-fetching files on return. There's no OPFS storage and no server ZIP fallback.
- The browser holds up to ~100 MB in memory for the largest ZIP.

### Decision 7: Hard cost guardrails
**Alternatives considered:**
- Budgets e-mail only
- No caps (the original)

**Chosen approach:**
- Lane caps (80/70/20).
- A **spend kill-switch** Lambda: if any lane is ≥ 90% busy for 15 min, it pauses bulk + heavy. Single PDFs keep working.
- **AWS Budgets** at $55 / $87 / $109 (the ₹12,500 ceiling, pre-tax).
- **Cost Anomaly Detection**.

**Why:**
- A stuck bug with every lane pinned costs (80×2 + 70×2 + 20×4) GB × 86,400 s × $0.0000166667 = **$547/day ≈ ₹62,600/day**, five times the monthly budget in a day.
- With the guard: ≈ 15 min at full tilt + 1 h of the single lane until someone acts ≈ **$15 ≈ ₹1,750 per incident**. The worst month (normal + one incident) is ≈ ₹7,000.

**Tradeoff accepted:**
- A real but sustained legitimate peak (> 15 min at ≥ 90%) would pause bulk until a human resumes it. That's rare by A2, and visible.

---

## 5. AI Usage Log
> Public links of conversations you had with AI.

| # | Conversation | What AI was used for | Link |
|---|---|---|---|
| 1 | Main chat (Claude) | First architecture + the draw.io diagram (3 pages: architecture, hard parts, tray UX), the `batch_status.py` sketch, and the additions "Mark failed" Lambda on the DLQ, renderers → DynamoDB, versioned templates | *[add public share link]* |
| 2 | Claude Code session: design review | A principal-engineer review of the diagram against every number in the brief (metrics M1–M17, anchors A1–A17); capacity, latency and cost math; web-checked facts (Lambda async payload 1 MB, PC and Lambda pricing) | *[add public link / exported transcript]* |
| 3 | Claude Code session: redesign + change log | A fully revised diagram with a 33-item change log (original → revised → why), and an interactive checklist to accept or reject each change | *[add link]* |
| 4 | Claude Code session: applying chosen changes | Applying only the changes I selected onto the original diagram, one at a time, with explanations, cost per change, and checks (validator + full-size renders) after each edit | *[add link]* |

**How I used AI, and where I overrode it** (keep what's accurate):
- **For exploration, not just generation.** I asked "what does #21 / #24 / #22, #29, #31 mean?" and "what's the cost of doing this?" before accepting changes. I picked **19 of the 33** proposed changes: 1, 3, 5, 6, 7, 8, 9, 11, 12, 14, 20, 22, 23, 24, 25, 26, 29, 31, 32.
- **I did not adopt (yet)** 2, 4, 10, 13, 15–19, 21, 27, 28, 30 and 33 (see §6).
- **Overrode the AI's threshold.** It proposed sending documents over 300 rows to the heavy lane. I set it to **≥ 450 rows**, and it then had to update the step text and the "Hard parts" card to match.
- **Caught AI inconsistencies:**
  - After the heavy renderer was added, the single-PDF step still said every file goes to the interactive renderer. I flagged it and it was fixed.
  - The kill-switch had been named "Cost guard", so I couldn't find it. It was renamed to match the change log.
- **The AI corrected its own earlier review** when re-checking the math:
  - One pre-warmed renderer is busy ~7% of the time at 1.6 clicks/min, not 0.2%.
  - A bulk cap of 50 runs at 100% load at 3 s renders, so it's 70.
- **Made the AI prove its claims.** I listed every requirement and asked for evidence, not assurances. That audit found two claims in the diagram with no mechanism behind them: the render cache ("same version") and the "Changed since generation" flag. Both were then specified (Decisions 3 and 4). It also produced the cold-start and warm-pool numbers in §3.3, which showed that 10 warm renderers would break the budget without fixing burst cold starts.
- **Kept scope tight.** I made the AI add only the feature I named, leave other text alone unless I approved it, and flag every number elsewhere that a change made stale (cost total, concurrency caps, risk rows).

---

## 6. Weaknesses & Future Improvements
> What is the weakest part of your design? If you had 2 more days, what would you improve? What would you change if this needed to support 10× the load?

### 6.1 The weakest part: the core numbers are modelled, not measured
Everything rests on **2–3 s and ~400 MB per render on a 2 GB Lambda**, a **1.5–3 s cold start**, the **450-row** threshold and **~3% large documents**. None of these has been benchmarked on our templates. If renders take 4 s, the bulk lane falls to ~1,050/min (95% busy), and the single p95 approaches 5 s whenever a cold start happens.
**Mitigation:** a benchmark gate before launch, and the fallback to 3 GB for the interactive and batch lanes. That costs more and needs the kill-switch trigger tightened to 10 min to keep the worst month inside budget.

### 6.2 Known gaps I chose not to fix yet (from the change log)
| Gap | Risk | Fix later |
|---|---|---|
| Downloads come straight from S3 signed URLs (no CloudFront) | Slower first byte at p95. Egress shares the monolith's free 100 GB. | CloudFront signed URLs: 1 TB free, connection pre-opened at the click |
| Archive is in Compliance mode from day 1, with a fixed 8 years | A setup mistake is stuck for 8 years. No legal holds. The retention margin is thin: an April invoice needs ~12 months to the 31 March year-end + 9 months to the 31 Dec return due date + 72 months = **93 months**, so 8 years (96 months) leaves only **3 months' margin**. Extensions of 2–3 months are common. FY 2017-18's 13-month extension would have left that invoice **10 months short**. | Governance mode for a 60-day pilot, then Compliance. Per-object retain-until = return due date + 72 months, or simply **FY end + 9 years** (27 months' margin). Object Lock lets retention be extended later, never shortened. Legal hold flag. |
| The Django → API Gateway → API Lambda → renderer hop | ~100 ms of the latency budget | Django async-invokes the renderer directly (≤ 256 KB inline) |
| Fixed 200-row chunk seams | Half-empty pages at every seam of a merged PDF | A measuring pass, then chunks that end on page breaks |
| Tray resume is localStorage + re-download | Closing the tab re-fetches every file | Keep fetched files in browser storage (OPFS); server-side ZIP parts ≤ 25 MB as a durable fallback |
| No "batch finished" notification | Users on flaky links must keep the tab open | Callback → Django → in-app / email / WhatsApp with a link |
| Template version is recorded per job, but older versions aren't guaranteed to stay in the image | A template deploy mid-batch could fail or mix layouts for jobs already in flight | Keep the last few template versions in the image; always render with the job's recorded version |
| Alarms don't watch click-to-download time | The 5 s target can regress silently | Alarms on time-to-ready p95, async event age, cold starts, throttles, OOM rate |
| No GST e-invoice (IRN) integration | Legal requirement for many B2B invoices (§7) | Django calls the IRP; IRN and signed QR go in the payload |
| Secrets in Secrets Manager | −$0.80/month possible | SSM Parameter Store (SecureString) |

### 6.3 With 2 more days
1. **Benchmark:** render time and peak memory against rows (50 → 2,000) on the real templates at 2 / 3 / 4 GB, the cold-start time with fonts, and PDF sizes. Then fix the 450 threshold, the chunk size and the lane memory from data.
2. **Load-test Django** at peak (1,000 singles/min + 10 batches/min) on a staging copy. Check hand-off p95 ≤ 150 ms, worker headroom, and the REPEATABLE READ snapshot cost on RDS.
3. **Add the two cheapest high-value gaps:** CloudFront for downloads, and the time-to-ready p95 alarm.
4. **Fix retention properly:** a Governance pilot, then Compliance, with due-date-based retain-until and legal holds. File the Lambda quota request (≥ 500).
5. **Write the runbook:** what the kill-switch does, how to resume, how to verify a PDF, and how to extend retention when CBIC extends a due date.

### 6.4 At 10× the load (10,000 singles/min + 10,000 bulk/min, ~300k PDFs/month)
| Area | At 1× | At 10× | Change needed |
|---|---|---|---|
| Single lane | 50 in flight / 80 | **500 in flight** | Cap ~650–700. Pre-warm a few more in the day. |
| Bulk lane | 50 / 70 | **500 in flight** | Cap ~700 (≈ 14,000/min) |
| Heavy lane | 12 / 20 | ~120 | Cap ~150–200. Render chunks in parallel. |
| Lambda quota | ≥ 500 | ~1,800 needed | Ask for ≥ 3,000, and consider spreading across two accounts or regions |
| **Django hand-offs** | 1.7 of 5 workers | **~17 workers** | **The bottleneck.** Let the browser call the PDF API directly with a Django-signed token (~1 ms in Django), or scale Django out. |
| RDS | ~17 txns/s | ~170 txns/s | Read replica for snapshot reads |
| DynamoDB | trivial | hot keys | Shard per-customer rate counters. Long-poll reads (10/s per waiter) → push "ready" via a DynamoDB stream instead. |
| S3 | trivial | ~170 PUT/s | Key prefixes by date/tenant (S3 allows 3,500 PUT/s per prefix) |
| Egress | 3–30 GB | 30–300 GB | CloudFront becomes mandatory (1 TB free) |
| **Cost** | ≈ $46 | **≈ $95–125** | ≈ ₹10,800–14,300: **at or over the budget** |

**What makes up the 10× cost:**
- Rendering ~$37
- Pre-warm ~$31
- S3 ~$10–25, of which lifecycle transitions alone are 300k × $0.02–0.05/1k = $6–15
- CloudWatch logs ~$9–22
- API, SQS and API Lambda ~$4–7
- DynamoDB ~$3
- Egress beyond the free 100 GB would add up to ~$22 more, unless CloudFront is used

**How to stay in budget at 10×:**
- **arm64 Lambda:** ~20% cheaper per GB-s, if Chromium builds work on it.
- **Right-size memory** from the benchmark.
- **Batch PDFs per invocation**, so cold starts and Chromium launches are shared.
- **Consider a Fargate Spot or EC2 base fleet for sustained load**, keeping Lambda for bursts. Sustained 10× is where always-on capacity starts to pay off.

---

## 7. One Thing the Problem Statement Didn't Mention
> What's something important for a production deployment that wasn't called out in the requirements? Why does it matter?

**GST e-invoicing: the IRN and signed QR code from the government's Invoice Registration Portal (IRP).**

These are GST invoices for Indian businesses. Above the turnover threshold (currently ₹5 crore), a B2B invoice is **not legally valid** unless it has been registered on the IRP. The PDF must then carry the **IRN** (Invoice Reference Number) and the **IRP-signed QR code**. The brief never mentions it, but it changes the pipeline:

- **Ordering:** registration must happen *before* rendering. A PDF rendered without an IRN is a non-compliant invoice, and with WORM storage that mistake is locked for 8 years.
- **Network:** our renderers deliberately have **no network access** (a security control). So **Django**, which already owns invoice data and GST logic, should call the IRP (directly or via a GSP), then put the IRN and signed QR into the JSON payload. The renderer just prints them. Renderers stay offline, and no NAT Gateway (~$41/month) is needed.
- **Failure modes:** the IRP has its own rate limits, outages and 24-hour cancellation rules. A bulk batch must handle "IRP unavailable" per document (status *Failed · Retry*) instead of rendering invalid invoices.
- **Two QR codes:** the IRP's signed QR is different from our own doc-ref QR used for tamper checks. The template needs space for both, and the SHA-256 must be taken after both are stamped.
- **Consistency:** the IRN is tied to exact invoice values. The T0 snapshot guarantees the PDF shows the same numbers that were registered.

*Close runners-up worth raising too:*
- the **DPDP Act 2023** (personal data in invoices versus 8-year WORM storage and deletion requests: keep only what's needed, which is why snapshots expire after 30 days)
- **disaster recovery** (the archive is in one region; cross-region replication of the locked bucket roughly doubles storage cost)
- an **alarm on the 5 s target itself** (time-to-ready p95)

---

## 8. Cost Estimation
> Provide a line-by-line monthly cost breakdown for your proposed infrastructure. Show your math.

**Basis:**
- AWS ap-south-1 list prices (approximate), **30,000 PDFs/month**, 2 GB renderers at 3 s.
- Dollars are **pre-tax**. Rupees use **₹97/$ (cautious; the market is ~₹93) × 1.18 GST = ₹114.46 per $**.
- The binding ceiling is ₹12,500 ÷ 114.46 = **$109.2 pre-tax**.

| # | Line item | Math | $/month |
|---|---|---|---|
| 1 | **Rendering (Lambda compute)** | 30,000 × 3 s × 2 GB = 180,000 GB-s × $0.0000166667 = $3.00. Heavy lane: 3% = 900 docs × 12 s × 4 GB = 43,200 GB-s = $0.72. Requests: 30k × $0.20/M ≈ $0.01. Cold-start init, a few hundred × ~2.5 s × 2 GB ≈ $0.03. | **$4** |
| 2 | **Pre-warmed renderers (provisioned concurrency)** | 2 × 2 GB × 312 h (09–21 IST, Mon–Sat ≈ 26 days × 12 h) + 1 × 2 GB × 418 h (all other hours) = 1,248 + 836 = 2,084 GB-h × $0.015/GB-h ($0.0000041667/GB-s) | **$31** |
| 3 | **API Gateway + API Lambda + SQS** | ~110k API requests (singles: POST + 1–2 waits; bulk: POST + 2 s polls + per-file URLs) × $1–3.5/M ≈ $0.1–0.4. API/long-poll Lambda ≈ 30k × 3 s × 128 MB = 11.5k GB-s ≈ $0.2, plus request fees. SQS: messages 3 ops × ~15k + Lambda poller long-polls on 3 queues (~5 pollers × 3/min × 43,200 min ≈ 0.65M per queue, 1M free) ≈ $0.4–0.8. | **$2** |
| 4 | **DynamoDB on-demand** | Writes ≈ 8 per doc (job, status changes, transactional counter) × 30k = 240k × $0.625/M = $0.15. Reads: long-poll checks every 100 ms ≈ 30 per single + batch polls ≈ 0.5M × $0.125/M = $0.06. Per-customer rate counters ≈ $0.02. Storage < 25 GB free. Headroom included. | **$1** |
| 5 | **S3 (work + archive) + lifecycle + downloads** | PUTs: 30k PDFs + ~300 snapshots × $0.005/1k = $0.15. Standard storage for the first 30 days: 3–30 GB × $0.025 ≈ $0.08–0.75. Glacier IR transitions: 30k × $0.02–0.05/1k = $0.6–1.5. GETs: ~60k × $0.0004/1k = $0.02. Glacier IR storage grows ~$0.015–0.15 per month of archive. Egress: 3–30 GB, inside the free 100 GB. | **$3** (rising to ~$4–17 by year 8) |
| 6 | **CloudWatch, ECR, Secrets + guard/digest** | ~10 alarms × $0.10 = $1.0. Logs 1–3 GB (Chromium is chatty; 14–30-day retention) × ~$0.67 = $0.7–2. ECR image ~1.5 GB × $0.10 = $0.15. Secrets Manager 2 × $0.40 = $0.80. Kill-switch + daily digest + Mark failed Lambdas ≈ $0.01. SES digest email ≈ $0. AWS Budgets (first 2) and Cost Anomaly Detection: free. | **$5** |
| | **Total (pre-tax)** | | **$46** |
| | **Total in ₹** | $46 × 114.46 | **≈ ₹5,270/month = 42% of ₹12,500** (≈ ₹5,050 at ₹93/$) |

**What the reasoning shows:**
- **The biggest line is keeping renderers warm ($31, 67% of the bill), not rendering ($4).** The 5 s target, not the volume, drives cost.
- Dropping pre-warm would cut the bill to ~$15, but quiet-hour clicks would then cold-start (6–8 s) and miss the target.
- **Cost of an extra PDF:** ≈ ₹0.02 for compute, and ≈ **₹0.02–0.03 all-in** once lifecycle transitions, logs and requests are added.
- The budget therefore holds **roughly 220–360k PDFs/month**, 7–12× today's volume.

**Cost over time and in bad months:**

| Scenario | Pre-tax | ₹ (incl. GST) |
|---|---|---|
| Month 1 (above) | $46 | ≈ ₹5,270 |
| Year 3, archive 108 GB–1.1 TB in Glacier IR | ~$47–52 | ≈ ₹5,400–6,000 |
| Year 8, archive 288 GB–2.9 TB | ~$48–60 | ≈ ₹5,500–6,900 |
| Worst month: one stuck bug caught by the kill-switch (+$15) | ~$61 | ≈ ₹7,000 |
| Same stuck bug **without** guardrails | $547 **per day** | ≈ ₹62,600 per day |
| 10× load (~300k PDFs/month, §6.4) | ~$95–125 | ≈ ₹10,800–14,300 |

**Deliberately not counted, and why:**
- **Lambda's always-free tier** (1M requests + 400k GB-s/month) would cover most of line 1. I don't rely on it: it's per account and may already be used by other workloads.
- **The NAT Gateway** (~$41 + $0.056/GB) is avoided, because renderers never need the VPC or the internet.
- **CloudFront** isn't used (a §6 gap).
- **KMS:** encryption uses SSE-S3 (free). PAdES signing later would be ≈ ₹150/month.
- **Data transfer out:** if the monolith already uses the free 100 GB, add 3–30 GB × $0.109 ≈ **$0.3–3.3**.
- **Staging/dev:** a second environment with pre-warm would add ~$31. Pre-warm should be off outside production.
- **The AWS Support plan** and the monolith's existing EC2/RDS/Redis costs (unchanged).
