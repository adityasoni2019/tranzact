```markdown




Draw.io link (download from here) - https://drive.google.com/file/d/1cYSbZ3ohgpqVCQT68G3R4FogNBJAS7M4/view?usp=sharing

Image attached at the end.



# Approach Document

## 1. Initial Understanding
> Before using any AI tools or doing research, what was your initial read of this
> problem? What did you think the hard parts were?

The one that I liked about it was that it's really based on a real life scenario. Having worked on something similar at work, it was refreshing to look it from a different lens and tech stack. The technical constraints also made sure that the solution is grounded in reality.

What I thought were the hard parts - 

1. Handling real life constraints of SMEs, and MSME businesses - Unreliable internet, designing UX for them, making the flow intuitive etc. 
2. Tamper proofing the documents. 
3. Handling large documents and that too bulk of them. 
4. Stale data UX

**## 2. Assumptions & Clarifying Questions**
> List any assumptions you made. In a real scenario, what questions
would you ask the
> product team or engineering lead before starting?

**ASSUMPTIONS:** 

1. An average PDF contains ~50 lines. 
2. HTML Templates are light and not CSS and image extensive.
3. For a PDF that has ~100 lines, I'm assuming the renderer takes roughly 300 ms to 1.2 seconds 
4. User base is in India (would add a bit of latency if otherwise) 
5. 1000/mins peaks are short bursts, and not the norm. 
6. Reasonable internet connection. 
7. Chromium instances remain persistent across PDFs. 

**CLARIFYING QUESTIONS:** 

1. What's the technical literacy of the users. 
2. How many types of devices are we going to support. 
3. More insights on the type of data we're handling. What's the average size, row count, how does an average template look like, etc. 
4. Do we need 3rd party user notification integration like whatsapp, etc. 

## 3. Capacity Planning & Math
> Show your calculations. How did you arrive at your resource requirements?

> Consider: memory, CPU, storage, network bandwidth, queue depth.

Single Peak - (1000/min)/60 = 16.7/second 
Bulk Peak - (10 batches/min)* 100 = 1000 PDFs /min
Combines worst case = 2000 PDFs/min 
Each PDF takes an average of ~1 - 3.5 seconds to render

**Memory, CPU and Lambda concurrency at the combined peak**

| Lane | Cap | In flight at peak | Memory each | Allocated (in flight) | vCPU (in flight) | Actually used* |
| --- | --- | --- | --- | --- | --- | --- |
| Single (interactive) | 80 | ~50 | 2 GB | 100 GB | ~58 | ~30–40 GB |
| Bulk (batch) | 70 | ~50 | 2 GB | 100 GB | ~58 | ~30–40 GB |
| Heavy (450+ rows, crashes) | 20 | ~12 | 4 GB | 48 GB | ~28 | ~8–12 GB |
| **Total** | **170** | **~112** |  | **248 GB** | **≈ 144** | **≈ 70–90 GB** |
| *If every lane hits its cap* |  | *170* |  | *380 GB* | *≈ 209* |  |

**Lane sizes (how many run at once)**

| Number | Why |
| --- | --- |
| **80** single (reserved) | About 50 busy at peak (1,000/min × 3 s). With 80, only 0.45% of clicks wait even at 3.5 s renders (70 slots would be 9%). Single has no queue and a 5 s target, so it gets headroom. |
| **70** bulk | Has a queue and no strict time target, so it only needs to keep up: 1,400/min capacity against 1,000/min (71% busy). The old 40 slots never caught up. |
| **20** heavy | About 3% of documents × 10–15 s each ≈ 10–15 busy at peak, so 50–75% busy |
| **170** reserved in total, **≥ 500** account limit | 170 renderers + ~50 long-polls + small functions + 100 AWS keeps free ≈ 300 needed; 500 gives burst headroom |

**Warm renderers (single lane only)**

| Number | Why |
| --- | --- |
| **2 warm, 09–21 IST, Mon–Sat** | Cold starts become rare in working hours (~0.2% of clicks), for about $31 a month |
| **1 warm at other hours** | Low night traffic (~1% cold), at half the cost |
| **0 warm for bulk** | A cold start adds ~3 s once to a batch that takes 6–90 s; warming 70 would cost about $655 a month |
| **Not 10 warm** | ≈ ₹13,840 a month, over budget, and it still doesn't cover a burst, which needs about 50 |

**Memory**

Need: about 0.6–0.8 GB per normal render (Chromium ~0.2 + Node + page ~0.4). Heavy is about 0.7–1 GB, with one 200-row chunk at a time.
Allocated: 2 GB per single or bulk sandbox, 4 GB per heavy sandbox.
Why it's safe: about a third of each sandbox is used, and one out-of-memory crash kills only its own sandbox.

**CPU**

Rule: Lambda gives about 1 vCPU per 1,769 MB, so 2 GB ≈ 1.16 vCPU and 4 GB ≈ 2.3 vCPU.
Peak: 100 × 1.16 + 12 × 2.3 ≈ 144 vCPU (≈ 209 at the caps).
Why 2 GB: rendering is CPU-bound. 1 GB would roughly double render time to 4–6 s, at the same cost per render.
Comparison: a server sized for this would be c6i.12xlarge class, about $1,450 a month.

**Storage**

PDFs: 30k × 0.1–1 MB = 3–30 GB a month. After 8 years that's 288 GB–2.9 TB, mostly in Glacier Instant Retrieval after 30 days, costing $1.4–14 a month by year 8.
Snapshots: a few MB per batch, deleted after 30 days, so under 1 GB at any time.
DynamoDB: about 300 bytes × 2.9M items over 8 years, so under 1 GB.
Caveats:
Cheap storage bills anything under 128 KB as 128 KB.
Moving 30k files a month costs about $0.6–1.5 a month.

**Network bandwidth**

Single-PDF peak: 1,000/min × 0.1–1 MB = 1.7–17 MB/s (13–133 Mbit/s) out of S3, which handles it easily.
Monthly downloads: 3–30 GB plus re-downloads. That's inside AWS's free 100 GB, but the free tier is shared with the Django app.
Bulk ZIP: 100 × 0.1–1 MB = 10–100 MB. At 512 kbps that's 2.6–26 min, which is why files are fetched one by one and the ZIP is built in the browser. A drop costs about 1 MB.
Inside AWS: Django → S3 (snapshots) and renderers → S3 stay in the region, so they're free.

**Queue depth**

Bulk queue: the worst case is 10 batches at once = 1,000 messages (each a small pointer, a few hundred bytes). 70 renderers clear them at 1,400/min, in about 43 s. The alarm fires if the queue age passes 60 s.
At peak: 1,000/min in against 1,400/min out (71% busy), so the queue shrinks instead of growing. The old 40-slot design (960/min) grew forever.
Heavy queue: about 60/min at peak (3% of 2,000) against 20 slots × (60 s ÷ 12 s) ≈ 100/min of capacity, so it stays shallow.
Dead-letter queue: should be 0; any message triggers an alarm.
Single PDFs have no queue. A click that finds all 80 slots busy waits in Lambda's own queue. That's 0.45% of clicks at 3.5 s renders, and max 60 s before the failure path.

## 4. Design Decisions (minimum 3)
> For each major decision, document:
> - What alternatives you considered
> - Why you chose the approach you did
> - What tradeoff you're accepting

**Decision 1: Isolated rendering lanes**
- Alternatives considered: One shared pool, priority queue, two-lane architecture.
- Chosen approach: Three lanes — Interactive (80), Batch (70), Heavy (20).
- Why: Prevents bulk jobs from starving single requests; isolates large PDFs and provides more memory for OOM retries.
- Tradeoff accepted: More infrastructure, reserved concurrency and slower heavy-document processing.

**Decision 2: Immutable bulk snapshots**
- Alternatives considered: Renderers querying Postgres live, sending entire payloads through HTTP, reading from Redis.
- Chosen approach: Freeze all documents in one Postgres REPEATABLE READ transaction at T0, upload snapshot to S3, and pass pointers to renderers.
- Why: Guarantees consistent batch data, eliminates renderer DB connections and avoids request-size limits.
- Tradeoff accepted: PDFs represent data at T0, not necessarily current data, but with the provision to see stale PDFs on UI and regenerate them; snapshots expire after 30 days. 

**Decision 3: Two storage buckets with different lifetimes**

Alternatives: One locked bucket for everything, S3 Standard forever, or Glacier Deep Archive.
Why: Only the PDFs need the 8-year lock. The data snapshots are raw customer data, so they expire after 30 days. Glacier Instant Retrieval keeps re-downloads and audits instant for several times less than Standard. Deep Archive takes hours to restore a file.
Tradeoff: Glacier Instant Retrieval bills each file as at least 128 KB, for at least 90 days, and charges per GB read back.

**Decision 4: How downloads and access work**

Alternatives: Send PDFs through Django or the API, or reuse Django's login on the AWS side.
Why: Downloads use 15-minute signed S3 links, so the files come straight from S3. Nothing large passes through Django or API Gateway, which caps requests at 10 MB and 29 s. The first 100 GB a month of downloads is free. Django's calls to the PDF service are signed, and the browser gets a 15-minute token for its own job. The PDF service never needs to know Django's users.
Tradeoff: Anyone who has a link can use it for 15 minutes.

## 5. AI Usage Log
> Public links of conversations you had with AI.

https://claude.ai/code/cshk_01N8qBQccYLwZSM2zYPbR8BY3EzEgJRZrmHVyUxxHrtKsj

https://claude.ai/code/cshk_01N8qBQfRPy3cn5izvsshMvLG2erofDsos85sQyqTTysSC

https://claude.ai/code/cshk_01N8qBQephPkezXbhmVGDAoQH7wPpz7CxpXwgjdiexhZn2

https://claude.ai/code/cshk_01N8qBQeAwnesM5o6xA44c1X89oxntpPPDBWTneke6Y3wT

## 6. Weaknesses & Future Improvements
> What is the weakest part of your design? If you had 2 more days, what
would you improve? What would you change if this needed to support 10x the load?

1. Weakness - Validation errors per row (missing fields, bad data)
2. Would think more on the UX side. 
3. Requests on cold lambdas would initially take time. 
4. Would smoothen up some rough edges on Archive flow.
5. Downloads come straight from S3 signed URLs (no CloudFront)
6. Would spend more time on benchmarking
7. Tighten up UX flows. 

| Area | At 1× | At 10× | Change needed |
| --- | --- | --- | --- |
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

## 7. One Thing the Problem Statement Didn't Mention
> What's something important for a production deployment that wasn't called out in the requirements? Why does it matter?

More info about the invoice templates would've really helped in painting overall picture better.

## 8. Cost Estimation
Provide a line-by-line monthly cost breakdown for your proposed infrastructure.

Show your math. We care more about the reasoning than the exact numbers.

| # | Line item | Math | $/month |
| --- | --- | --- | --- |
| 1 | **Rendering (Lambda compute)** | 30,000 × 3 s × 2 GB = 180,000 GB-s × $0.0000166667 = $3.00. Heavy lane: 3% = 900 docs × 12 s × 4 GB = 43,200 GB-s = $0.72. Requests: 30k × $0.20/M ≈ $0.01. Cold-start init, a few hundred × ~2.5 s × 2 GB ≈ $0.03. | **$4** |
| 2 | **Pre-warmed renderers (provisioned concurrency)** | 2 × 2 GB × 312 h (09–21 IST, Mon–Sat ≈ 26 days × 12 h) + 1 × 2 GB × 418 h (all other hours) = 1,248 + 836 = 2,084 GB-h × $0.015/GB-h ($0.0000041667/GB-s) | **$31** |
| 3 | **API Gateway + API Lambda + SQS** | ~110k API requests (singles: POST + 1–2 waits; bulk: POST + 2 s polls + per-file URLs) × $1–3.5/M ≈ $0.1–0.4. API/long-poll Lambda ≈ 30k × 3 s × 128 MB = 11.5k GB-s ≈ $0.2, plus request fees. SQS: messages 3 ops × ~15k + Lambda poller long-polls on 3 queues (~5 pollers × 3/min × 43,200 min ≈ 0.65M per queue, 1M free) ≈ $0.4–0.8. | **$2** |
| 4 | **DynamoDB on-demand** | Writes ≈ 8 per doc (job, status changes, transactional counter) × 30k = 240k × $0.625/M = $0.15. Reads: long-poll checks every 100 ms ≈ 30 per single + batch polls ≈ 0.5M × $0.125/M = $0.06. Per-customer rate counters ≈ $0.02. Storage < 25 GB free. Headroom included. | **$1** |
| 5 | **S3 (work + archive) + lifecycle + downloads** | PUTs: 30k PDFs + ~300 snapshots × $0.005/1k = $0.15. Standard storage for the first 30 days: 3–30 GB × $0.025 ≈ $0.08–0.75. Glacier IR transitions: 30k × $0.02–0.05/1k = $0.6–1.5. GETs: ~60k × $0.0004/1k = $0.02. Glacier IR storage grows ~$0.015–0.15 per month of archive. Egress: 3–30 GB, inside the free 100 GB. | **$3** (rising to ~$4–17 by year 8) |
| 6 | **CloudWatch, ECR, Secrets + guard/digest** | ~10 alarms × $0.10 = $1.0. Logs 1–3 GB (Chromium is chatty; 14–30-day retention) × ~$0.67 = $0.7–2. ECR image ~1.5 GB × $0.10 = $0.15. Secrets Manager 2 × $0.40 = $0.80. Kill-switch + daily digest + Mark failed Lambdas ≈ $0.01. SES digest email ≈ $0. AWS Budgets (first 2) and Cost Anomaly Detection: free. | **$5** |
|  | **Total (pre-tax)** |  | **$46** |
|  | **Total in ₹** | $46 × 114.46 | **≈ ₹5,270/month = 42% of ₹12,500** (≈ ₹5,050 at ₹93/$) |



```

<img width="1421" height="980" alt="image" src="https://github.com/user-attachments/assets/8666c035-2531-4840-ad61-70393703a173" />
