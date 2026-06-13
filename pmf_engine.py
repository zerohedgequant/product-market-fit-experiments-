#!/usr/bin/env python3
"""
PMF ENGINE - single-file autonomous demand-validation pipeline
================================================================
Mines unmet needs -> generates falsifiable offers -> builds landing pages ->
measures money-grade signals -> makes Bayesian kill/scale decisions.

Subcommands:
  python pmf_engine.py mine        --subreddits freelance,smallbusiness --out mined.json
  python pmf_engine.py hypothesize --in mined.json --out hypotheses.json   (needs ANTHROPIC_API_KEY)
  python pmf_engine.py pagegen     --hypotheses hypotheses.json --outdir pages
  python pmf_engine.py portfolio   --in experiments.json

Each stage reads/writes JSON, so you can inspect and edit between runs.
Standard library only; no third-party deps.

HUMAN-IN-THE-LOOP (intentionally NOT automated - your money, identity, ToS):
  - Ad accounts + spend (aged accounts, gradual ramp, one root domain + subpaths)
  - Stripe Payment Link per experiment for the refundable $5 deposit
  - Hosting deploy (Cloudflare Pages) under one root domain
  - Event collector (~20-line Cloudflare Worker for the page beacon)
  - Calls with depositors - highest-bandwidth signal; never automate
"""

import argparse, json, math, os, re, time, pathlib, urllib.request, urllib.parse

LANDING_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{{PRODUCT_NAME}} — {{TAGLINE}}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Public+Sans:wght@400;500;700&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
  :root{
    --ink:#16213a;        /* deep inbox navy */
    --paper:#fbfbf9;      /* near-white, slightly warm */
    --rule:#e3e2dc;       /* hairline */
    --mark:#ffe34d;       /* highlighter yellow — the one accent */
    --mute:#6b7280;
    --mono:'IBM Plex Mono',monospace;
  }
  *{margin:0;padding:0;box-sizing:border-box}
  body{background:var(--paper);color:var(--ink);font:400 17px/1.65 'Public Sans',sans-serif;-webkit-font-smoothing:antialiased}
  .wrap{max-width:880px;margin:0 auto;padding:0 24px}
  header{padding:28px 0;display:flex;justify-content:space-between;align-items:baseline;border-bottom:1px solid var(--rule)}
  .logo{font:500 15px var(--mono);letter-spacing:.04em}
  .logo b{background:linear-gradient(transparent 55%,var(--mark) 55%)}
  .badge{font:400 12px var(--mono);color:var(--mute)}

  .hero{padding:72px 0 48px}
  h1{font:400 clamp(38px,6vw,58px)/1.12 'Instrument Serif',serif;letter-spacing:-.01em;max-width:15ch}
  h1 em{font-style:italic;background:linear-gradient(transparent 62%,var(--mark) 62%);padding:0 .08em}
  .sub{margin-top:22px;font-size:19px;color:#3c4456;max-width:52ch}

  /* signature: email line morphing into a tracker row */
  .morph{margin:56px 0;border:1px solid var(--rule);border-radius:10px;overflow:hidden;background:#fff}
  .morph-head{font:500 12px var(--mono);color:var(--mute);padding:10px 16px;border-bottom:1px solid var(--rule);display:flex;gap:8px;align-items:center}
  .dot{width:8px;height:8px;border-radius:50%;background:var(--rule)}
  .stage{position:relative;height:150px;font:400 14px var(--mono)}
  .email,.row{position:absolute;left:0;right:0;padding:18px 20px}
  .email{animation:fadeEmail 6s infinite}
  .email .from{font-weight:500}
  .email .body{color:var(--mute);margin-top:4px}
  .row{opacity:0;animation:fadeRow 6s infinite;display:grid;grid-template-columns:1.2fr 1fr 1fr .8fr;gap:10px;align-items:center;top:38px}
  .cell{background:var(--paper);border:1px solid var(--rule);border-radius:6px;padding:8px 10px;font-size:12.5px;white-space:nowrap;overflow:hidden}
  .cell.hot{background:var(--mark);border-color:var(--mark);font-weight:500}
  .arrow{position:absolute;top:118px;left:20px;font:400 12px var(--mono);color:var(--mute);opacity:0;animation:fadeArrow 6s infinite}
  @keyframes fadeEmail{0%,30%{opacity:1;transform:none}45%,80%{opacity:0;transform:translateY(-8px)}95%,100%{opacity:1;transform:none}}
  @keyframes fadeRow{0%,38%{opacity:0;transform:translateY(8px)}52%,82%{opacity:1;transform:none}95%,100%{opacity:0}}
  @keyframes fadeArrow{0%,40%{opacity:0}55%,80%{opacity:1}95%,100%{opacity:0}}
  @media (prefers-reduced-motion: reduce){
    .email{animation:none;opacity:0}.row{animation:none;opacity:1}.arrow{animation:none;opacity:1}
  }

  .how{padding:24px 0 8px;border-top:1px solid var(--rule)}
  .how h2{font:400 26px 'Instrument Serif',serif;margin-bottom:28px}
  .steps{display:grid;grid-template-columns:repeat(3,1fr);gap:28px}
  .step p{color:#3c4456;font-size:15.5px;margin-top:6px}
  .step .k{font:500 13px var(--mono)}
  @media(max-width:640px){.steps{grid-template-columns:1fr}}

  .offer{margin:64px 0;padding:36px;border:1.5px solid var(--ink);border-radius:12px;background:#fff}
  .price{font:400 44px 'Instrument Serif',serif}
  .price small{font:400 15px 'Public Sans';color:var(--mute)}
  .offer p{margin:14px 0 22px;max-width:50ch;color:#3c4456}
  .cta{display:inline-block;background:var(--ink);color:#fff;font:500 16px 'Public Sans';
       padding:15px 30px;border-radius:8px;border:none;cursor:pointer;text-decoration:none}
  .cta:focus-visible{outline:3px solid var(--mark);outline-offset:3px}
  .cta:hover{background:#0e1730}
  .fine{font-size:13px;color:var(--mute);margin-top:14px}

  footer{padding:36px 0 56px;border-top:1px solid var(--rule);font:400 12.5px var(--mono);color:var(--mute)}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="logo"><b>{{PRODUCT_NAME}}</b></div>
    <div class="badge">founding cohort · limited to 50</div>
  </header>

  <section class="hero">
    <h1>Your client tracker, <em>filled in by your inbox.</em></h1>
    <p class="sub">{{SUBHEAD}}</p>

    <div class="morph" aria-label="An email becoming a tracker row automatically">
      <div class="morph-head"><span class="dot"></span><span class="dot"></span><span class="dot"></span>&nbsp;inbox → tracker</div>
      <div class="stage">
        <div class="email">
          <div class="from">Maya Chen &lt;maya@brightco.com&gt;</div>
          <div class="body">"Loved the proposal — can we start March 3rd? Budget approved at $2,400."</div>
        </div>
        <div class="row" role="presentation">
          <div class="cell">Maya Chen · BrightCo</div>
          <div class="cell hot">Won · $2,400</div>
          <div class="cell">Starts Mar 3</div>
          <div class="cell">↻ follow-up set</div>
        </div>
        <div class="arrow">no copy-paste. it just appeared.</div>
      </div>
    </div>
  </section>

  <section class="how">
    <h2>How it works</h2>
    <div class="steps">
      <div class="step"><div class="k">connect</div><p>Read-only link to Gmail or Outlook. Nothing is sent on your behalf, ever.</p></div>
      <div class="step"><div class="k">extract</div><p>New client, agreed price, deadline, waiting-on-them vs waiting-on-you — pulled from the thread itself.</p></div>
      <div class="step"><div class="k">act</div><p>One sheet of truth plus a Monday digest: who to chase, what's due, what you're owed.</p></div>
    </div>
  </section>

  <section class="offer">
    <div class="price">$<span id="price">{{PRICE}}</span>/mo <small>— founding price, locked forever</small></div>
    <p>We're onboarding 50 founding users. Reserve your spot with a <strong>fully refundable $5 deposit</strong> — refunded automatically if we don't launch within 60 days, or any time you ask. The deposit is the only honest way for us to know who actually wants this.</p>
    <a class="cta" id="cta" href="#reserve">Reserve a founding spot — $5, refundable</a>
    <p class="fine">No subscription starts until you explicitly confirm after launch. Cancel the reservation with one click.</p>
  </section>

  <footer>
    {{PRODUCT_NAME}} is in validation. We'd rather tell you that than fake it. · contact: {{CONTACT_EMAIL}} · <a href="#" style="color:inherit">privacy</a>
  </footer>
</div>

<script>
/* ---- experiment instrumentation ---------------------------------------
   Variant from URL (?v=a|b) controls price; every event carries it.
   Wire ENDPOINT to your collector (Cloudflare Worker / Supabase edge fn).
   Also fire Meta Pixel / Google tag here so the ad platform optimizes
   on the RIGHT event (deposit_intent, not page_view).                  */
const ENDPOINT = "{{TRACK_ENDPOINT}}";          // e.g. https://t.yourdomain.com/e
const EXPERIMENT = "{{EXPERIMENT_ID}}";
const PRICES = {a: "{{PRICE}}", b: "{{PRICE_B}}"};
const v = new URLSearchParams(location.search).get("v") || "a";
document.getElementById("price").textContent = PRICES[v] || PRICES.a;

function track(event, extra={}) {
  const payload = {experiment: EXPERIMENT, variant: v, event,
                   ts: Date.now(), ref: document.referrer, ...extra};
  try { navigator.sendBeacon(ENDPOINT, JSON.stringify(payload)); } catch(e){}
  console.debug("track:", payload);
}
track("page_view");
let maxScroll = 0;
addEventListener("scroll", () => {
  const d = Math.round(100 * scrollY / (document.body.scrollHeight - innerHeight));
  if (d >= maxScroll + 25) { maxScroll = d; track("scroll_depth", {depth: d}); }
}, {passive: true});
document.getElementById("cta").addEventListener("click", () => {
  track("deposit_intent");
  // Step 2 of the ladder: redirect to a real Stripe Payment Link for the
  // refundable $5 deposit. Card entry = your level-5 signal.
  // location.href = "https://buy.stripe.com/XXXX?client_reference_id=" + EXPERIMENT + "_" + v;
  alert("Wire your Stripe Payment Link here — this click is already logged as deposit_intent.");
});
</script>
</body>
</html>
"""

# ====================== STAGE 1: MINE ======================

from dataclasses import dataclass, asdict, field

UA = {"User-Agent": "pmf-engine/0.1 (research; contact: you@example.com)"}

# --- Pain-pattern lexicon -----------------------------------------------
# Tier weights reflect signal quality, not frequency.
# Workaround language >> complaint language, spend language >> everything.
PATTERNS = {
    "spend": (3.0, [
        r"\bI (?:pay|paid|am paying|spend|spent)\b.{0,40}\b(?:for|on)\b",
        r"\$\d+\s*/?\s*(?:mo|month|year|yr)\b",
        r"\bhired (?:a|an|someone)\b",
        r"\bsubscri(?:be|ption)\b.{0,30}\bjust (?:to|for)\b",
    ]),
    "workaround": (2.0, [
        r"\bI (?:currently|just) use a? ?(?:spreadsheet|google sheet|notion|airtable|whatsapp|excel)\b",
        r"\bmanually\b.{0,50}\b(?:every|each) (?:day|week|month|time)\b",
        r"\bcobbled together\b|\bduct.?tape\b|\bhack(?:ed|y)? (?:together|solution)\b",
        r"\bcopy.?past(?:e|ing)\b.{0,40}\b(?:between|from|into)\b",
        r"\bexport(?:ing)? .{0,30}\bthen\b.{0,30}\bimport(?:ing)?\b",
    ]),
    "time_cost": (1.5, [
        r"\btakes? (?:me )?\d+\+? ?(?:hours?|hrs?|minutes?)\b",
        r"\bevery (?:single )?(?:week|month|day) I (?:have to|need to|spend)\b",
        r"\bwast(?:e|ing) (?:so much |hours of )?time\b",
    ]),
    "tool_seeking": (1.0, [
        r"\bis there (?:a|any) (?:tool|app|software|service)\b",
        r"\bwhat (?:do you|does everyone) use (?:for|to)\b",
        r"\blooking for (?:a|an) (?:tool|app|alternative)\b",
        r"\bwhy is there no\b|\bcan'?t find (?:a|any)(?:thing)?\b",
    ]),
    "complaint_only": (0.3, [   # weak — curiosity-level signal
        r"\b(?:annoying|frustrating|nightmare|drives me crazy|hate)\b",
    ]),
}
COMPILED = {k: (w, [re.compile(p, re.I) for p in ps]) for k, (w, ps) in PATTERNS.items()}


@dataclass
class Candidate:
    source: str
    url: str
    title: str
    snippet: str
    score: float
    hits: dict = field(default_factory=dict)
    persona_hint: str = ""


def score_text(text: str) -> tuple[float, dict]:
    """Sum of tier weights for tiers that fire (capped 1 hit/tier so one
    spammy post can't dominate). Max possible = 7.8."""
    score, hits = 0.0, {}
    for tier, (weight, regexes) in COMPILED.items():
        for rx in regexes:
            m = rx.search(text)
            if m:
                score += weight
                hits[tier] = m.group(0)[:80]
                break
    return score, hits


def fetch_json(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def mine_subreddit(sub: str, query: str | None, limit: int = 100):
    """Pull newest/top posts; .json endpoints need no auth."""
    if query:
        url = (f"https://www.reddit.com/r/{sub}/search.json?q={urllib.parse.quote(query)}"
               f"&restrict_sr=1&sort=new&limit={limit}")
    else:
        url = f"https://www.reddit.com/r/{sub}/new.json?limit={limit}"
    data = fetch_json(url)
    out = []
    for child in data.get("data", {}).get("children", []):
        d = child["data"]
        text = f"{d.get('title','')}\n{d.get('selftext','')}"
        s, hits = score_text(text)
        if s >= 2.0:  # require at least workaround-tier evidence
            out.append(Candidate(
                source=f"r/{sub}", url="https://reddit.com" + d.get("permalink", ""),
                title=d.get("title", "")[:140], snippet=d.get("selftext", "")[:500],
                score=round(s, 2), hits=hits, persona_hint=sub,
            ))
    return out


def mine_hn(query: str, pages: int = 2):
    out = []
    for p in range(pages):
        url = (f"https://hn.algolia.com/api/v1/search_by_date?query={urllib.parse.quote(query)}"
               f"&tags=(ask_hn,comment)&page={p}")
        data = fetch_json(url)
        for h in data.get("hits", []):
            text = f"{h.get('title') or ''}\n{h.get('comment_text') or h.get('story_text') or ''}"
            s, hits = score_text(text)
            if s >= 2.0:
                out.append(Candidate(
                    source="hn", url=f"https://news.ycombinator.com/item?id={h['objectID']}",
                    title=(h.get("title") or h.get("story_title") or "")[:140],
                    snippet=text[:500], score=round(s, 2), hits=hits,
                ))
        time.sleep(0.5)
    return out


def mine_main(args):

    candidates: list[Candidate] = []
    for sub in args.subreddits.split(","):
        try:
            candidates += mine_subreddit(sub.strip(), args.query)
        except Exception as e:
            print(f"[warn] r/{sub}: {e}")
        time.sleep(2)  # be polite; reddit 429s aggressive scrapers
    try:
        candidates += mine_hn(args.hn_query)
    except Exception as e:
        print(f"[warn] hn: {e}")

    candidates.sort(key=lambda c: c.score, reverse=True)
    with open(args.out, "w") as f:
        json.dump([asdict(c) for c in candidates], f, indent=2)
    print(f"mined {len(candidates)} candidates -> {args.out}")
    for c in candidates[:10]:
        print(f"  [{c.score}] {c.source} :: {c.title}")

# ================== STAGE 2: HYPOTHESIZE ===================

MODEL = "claude-sonnet-4-6"

SYSTEM = """You convert raw market-pain evidence into falsifiable startup offer hypotheses.

Rules:
- A hypothesis is an OFFER, not an idea: specific persona + specific promise + specific price.
- It must be testable with a landing page in <1 week. No platforms, no marketplaces, no network-effect businesses.
- Prefer hypotheses where the evidence shows an existing PAID or time-expensive workaround.
- Be ruthless: if the evidence is complaint-only with no workaround, output verdict "discard".

Respond ONLY with JSON (no markdown fences):
{
 "verdict": "test" | "discard",
 "persona": "...", 
 "pain": "...",
 "current_workaround": "...",
 "offer": "one-sentence promise in customer language",
 "price_points_to_test": [..],          // 2-3 monthly USD prices
 "kill_criteria": "what result would falsify this",
 "ad_angle": "one ad headline (<=10 words)",
 "risk": "the biggest reason this signal might be fake"
}"""


def call_claude(prompt: str) -> dict:
    body = json.dumps({
        "model": MODEL, "max_tokens": 1000, "system": SYSTEM,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=body,
        headers={"Content-Type": "application/json",
                 "x-api-key": os.environ["ANTHROPIC_API_KEY"],
                 "anthropic-version": "2023-06-01"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    text = "".join(b.get("text", "") for b in data["content"] if b["type"] == "text")
    return json.loads(text.strip().removeprefix("```json").removesuffix("```"))


def hypothesize_main(args):

    with open(args.inp) as f:
        mined = json.load(f)[: args.top]

    hyps = []
    for c in mined:
        prompt = (f"Evidence from {c['source']} ({c['url']}):\n"
                  f"Title: {c['title']}\nText: {c['snippet']}\n"
                  f"Signal tiers that fired: {json.dumps(c['hits'])}\n"
                  f"Persona hint: {c.get('persona_hint','unknown')}")
        try:
            h = call_claude(prompt)
            h["evidence_url"] = c["url"]
            h["mine_score"] = c["score"]
            if h.get("verdict") == "test":
                hyps.append(h)
                print(f"[test]    {h['offer']}")
            else:
                print(f"[discard] {c['title'][:60]}")
        except Exception as e:
            print(f"[error] {c['title'][:50]}: {e}")

    with open(args.out, "w") as f:
        json.dump(hyps, f, indent=2)
    print(f"\n{len(hyps)} testable hypotheses -> {args.out}")

# ===================== STAGE 3: PAGEGEN ====================

# template embedded as LANDING_TEMPLATE constant above


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def render(h: dict, track_endpoint: str, contact: str) -> tuple[str, str]:
    name = h.get("product_name") or h["offer"].split()[0].title()
    prices = h.get("price_points_to_test", [12, 19])
    slug = slugify(h.get("product_name") or h["offer"])
    html = LANDING_TEMPLATE
    subs = {
        "{{PRODUCT_NAME}}": name,
        "{{TAGLINE}}": h["offer"][:70],
        "{{SUBHEAD}}": h.get("subhead") or
            f"For {h['persona']}: {h['offer']} Stop maintaining it by hand — "
            f"you have better things to do than {h['current_workaround'].lower()}.",
        "{{PRICE}}": str(prices[0]),
        "{{PRICE_B}}": str(prices[1] if len(prices) > 1 else prices[0]),
        "{{EXPERIMENT_ID}}": slug,
        "{{TRACK_ENDPOINT}}": track_endpoint,
        "{{CONTACT_EMAIL}}": contact,
    }
    for k, v in subs.items():
        html = html.replace(k, v)
    return slug, html


def pagegen_main(args):

    out = pathlib.Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    hyps = json.load(open(args.hypotheses))
    for h in hyps:
        slug, html = render(h, args.endpoint, args.contact)
        (out / f"{slug}.html").write_text(html)
        print(f"generated {out}/{slug}.html  (variants: ?v=a / ?v=b)")

# ==================== STAGE 5: PORTFOLIO ===================

from dataclasses import dataclass

# ---- Beta-Binomial core --------------------------------------------------

def beta_cdf(x: float, a: float, b: float, steps: int = 4000) -> float:
    """Regularized incomplete beta via Simpson integration (no scipy needed)."""
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    lbeta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    h = x / steps
    total = 0.0
    for i in range(steps + 1):
        t = i * h
        if t in (0.0, 1.0):
            f = 0.0
        else:
            f = math.exp((a - 1) * math.log(t) + (b - 1) * math.log(1 - t) - lbeta)
        w = 1 if i in (0, steps) else (4 if i % 2 else 2)
        total += w * f
    return min(1.0, total * h / 3)


def prob_rate_above(threshold: float, conversions: int, clicks: int,
                    prior_a: float = 1.0, prior_b: float = 30.0) -> float:
    """P(true conversion rate > threshold | data).
    Prior Beta(1,30): weakly pessimistic, mean ~3.2% — encodes 'most
    landing-page offers convert poorly', shrinking early lucky streaks."""
    a = prior_a + conversions
    b = prior_b + (clicks - conversions)
    return 1.0 - beta_cdf(threshold, a, b)


# ---- Decisions -------------------------------------------------------------

THRESHOLDS = {"email": 0.08, "card_entry": 0.010}
SCALE_AT, KILL_AT = 0.80, 0.05
MIN_CLICKS = 80          # don't decide on tiny samples

@dataclass
class Decision:
    name: str
    signal: str
    clicks: int
    conversions: int
    p_win: float
    action: str           # scale | kill | continue
    spend: float
    info_per_dollar: float  # bits of entropy reduction per $ (efficiency metric)


def entropy(p):  # binary entropy in bits
    if p <= 0 or p >= 1: return 0.0
    return -(p * math.log2(p) + (1 - p) * math.log2(1 - p))


def decide(exp: dict) -> Decision:
    thr = THRESHOLDS[exp["signal"]]
    p = prob_rate_above(thr, exp["conversions"], exp["clicks"])
    if exp["clicks"] < MIN_CLICKS:
        action = "continue"
    elif p >= SCALE_AT:
        action = "scale"
    elif p <= KILL_AT:
        action = "kill"
    else:
        action = "continue"
    # information gained vs an uninformed 50/50 prior on "is this a winner"
    info = (1.0 - entropy(p))
    ipd = info / max(exp["spend"], 1e-9)
    return Decision(exp["name"], exp["signal"], exp["clicks"], exp["conversions"],
                    round(p, 4), action, exp["spend"], round(ipd * 1000, 3))


# ---- Portfolio-level honesty ----------------------------------------------

def portfolio_precision(decisions: list[Decision], base_rate: float = 0.04) -> dict:
    """Given an assumed base rate of true winners among hypotheses, estimate
    what fraction of 'scale' flags are real. Sensitivity/FPR are derived
    empirically here from the flags themselves (crude but honest)."""
    flagged = [d for d in decisions if d.action == "scale"]
    n = len(decisions)
    if not flagged or n == 0:
        return {"flagged": 0, "expected_true": 0, "expected_false": 0, "precision": None}
    # Each flag's posterior already encodes its own reliability:
    expected_true = sum(d.p_win for d in flagged)
    expected_false = len(flagged) - expected_true
    return {
        "flagged": len(flagged),
        "expected_true": round(expected_true, 1),
        "expected_false": round(expected_false, 1),
        "precision": round(expected_true / len(flagged), 2),
        "note": ("Posteriors use a pessimistic prior; if your mining stage improves "
                 f"(base rate > {base_rate:.0%}), raise prior_a accordingly."),
    }


def portfolio_main(args):
    with open(args.inp) as f:
        experiments = json.load(f)

    decisions = [decide(e) for e in experiments]
    decisions.sort(key=lambda d: d.p_win, reverse=True)

    print(f"{'experiment':<32}{'signal':<12}{'clicks':>7}{'conv':>6}{'P(win)':>8}"
          f"{'action':>10}{'info/$ (mbit)':>15}")
    print("-" * 90)
    for d in decisions:
        print(f"{d.name:<32}{d.signal:<12}{d.clicks:>7}{d.conversions:>6}"
              f"{d.p_win:>8.3f}{d.action:>10}{d.info_per_dollar:>15}")

    print("\nPortfolio honesty check:")
    print(json.dumps(portfolio_precision(decisions), indent=2))

# ======================================================================
# CLI dispatch
# ======================================================================
def build_parser():
    p = argparse.ArgumentParser(description="PMF engine - single-file pipeline")
    sub = p.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("mine")
    m.add_argument("--subreddits", default="freelance,smallbusiness")
    m.add_argument("--query", default=None)
    m.add_argument("--hn-query", dest="hn_query", default="is there a tool")
    m.add_argument("--out", default="mined.json")
    m.set_defaults(func=mine_main)

    h = sub.add_parser("hypothesize")
    h.add_argument("--in", dest="inp", default="mined.json")
    h.add_argument("--out", default="hypotheses.json")
    h.add_argument("--top", type=int, default=15)
    h.set_defaults(func=hypothesize_main)

    g = sub.add_parser("pagegen")
    g.add_argument("--hypotheses", default="hypotheses.json")
    g.add_argument("--outdir", default="pages")
    g.add_argument("--endpoint", default="https://t.example.com/e")
    g.add_argument("--contact", default="hello@example.com")
    g.set_defaults(func=pagegen_main)

    pf = sub.add_parser("portfolio")
    pf.add_argument("--in", dest="inp", default="experiments.json")
    pf.set_defaults(func=portfolio_main)
    return p


if __name__ == "__main__":
    a = build_parser().parse_args()
    a.func(a)
