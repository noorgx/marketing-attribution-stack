"""Writes docs/diagrams/architecture.drawio (9 pages). Run: python scripts/generate_diagrams.py
Export: draw.io -x -f png -p <page> -o docs/diagrams/<n>.png docs/diagrams/architecture.drawio
"""

import pathlib
from xml.sax.saxutils import escape

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "diagrams" / "architecture.drawio"

# One color meaning on every page
OURS = "#D9480F"  # built in this repo
SAAS = "#1C7ED6"  # outside services: GA4, Google Ads, Meta, BI tools
DATA = "#2B8A3E"  # data stores and queues
INFRA = "#495057"  # hosting, CI, network
GREY = "#868E96"
FILL = {OURS: "#FFF4E6", SAAS: "#E7F5FF", DATA: "#EBFBEE", INFRA: "#F1F3F5"}


class Page:
    def __init__(self, key, name, w=1500, h=900):
        self.key, self.name, self.w, self.h = key, name, w, h
        self.cells, self.n = [], 1

    def id(self):
        self.n += 1
        return f"{self.key}{self.n}"

    def add(self, style, value="", x=0, y=0, w=120, h=60, parent="1", edge=False, src=None, tgt=None, points=None):
        cid = self.id()
        a = f'id="{cid}" value="{escape(value, {chr(34): "&quot;"})}" style="{style}" parent="{parent}"'
        if edge:
            a += ' edge="1"' + (f' source="{src}"' if src else "") + (f' target="{tgt}"' if tgt else "")
            pts = ""
            if points:
                pts = '<Array as="points">' + "".join(f'<mxPoint x="{px}" y="{py}"/>' for px, py in points) + "</Array>"
            geo = f'<mxGeometry relative="1" as="geometry">{pts}</mxGeometry>'
        else:
            a += ' vertex="1"'
            geo = f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/>'
        self.cells.append(f"<mxCell {a}>{geo}</mxCell>")
        return cid

    def title(self, text, sub=""):
        self.add("text;html=1;fontSize=20;fontStyle=1;align=left;verticalAlign=middle;", text, 40, 16, 900, 32)
        if sub:
            self.add(
                "text;html=1;fontSize=12;fontColor=#495057;align=left;verticalAlign=middle;", sub, 40, 46, 1100, 22
            )

    def icon(self, shape, label, x, y, color, w=54, h=54):
        return self.add(
            f"shape={shape};html=1;fillColor={color};strokeColor=none;verticalLabelPosition=bottom;"
            "verticalAlign=top;align=center;fontSize=11;whiteSpace=wrap;labelWidth=130;labelBackgroundColor=#FFFFFF;",
            label,
            x,
            y,
            w,
            h,
        )

    def box(self, label, x, y, w, h, color, bold=False, size=12):
        return self.add(
            f"rounded=1;arcSize=8;html=1;whiteSpace=wrap;fillColor={FILL.get(color, '#FFFFFF')};strokeColor={color};"
            f"strokeWidth=1.5;fontSize={size};{'fontStyle=1;' if bold else ''}",
            label,
            x,
            y,
            w,
            h,
        )

    def db(self, label, x, y, w=110, h=70, color=DATA):
        return self.add(
            f"shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=10;html=1;whiteSpace=wrap;fillColor={FILL[color]};"
            f"strokeColor={color};strokeWidth=1.5;fontSize=11;",
            label,
            x,
            y,
            w,
            h,
        )

    def queue(self, label, x, y, w=120, h=44):
        return self.add(
            f"shape=mxgraph.basic.layered_rect;dx=8;html=1;whiteSpace=wrap;fillColor={FILL[DATA]};strokeColor={DATA};"
            "strokeWidth=1.5;fontSize=11;",
            label,
            x,
            y,
            w,
            h,
        )

    def group(self, label, x, y, w, h, color, dashed=True):
        return self.add(
            f"rounded=1;arcSize=3;html=1;fillColor=none;{'dashed=1;' if dashed else ''}strokeColor={color};strokeWidth=2;"
            f"verticalAlign=top;align=left;spacingLeft=10;spacingTop=4;fontStyle=1;fontColor={color};fontSize=12;",
            label,
            x,
            y,
            w,
            h,
        )

    def person(self, label, x, y):
        return self.add(
            "shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;html=1;outlineConnect=0;fontSize=12;"
            "strokeColor=#343A40;fillColor=#FFFFFF;",
            label,
            x,
            y,
            30,
            56,
        )

    def arrow(self, s, t, label="", color=GREY, dashed=False, points=None, both=False):
        return self.add(
            f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=block;endFill=1;strokeColor={color};strokeWidth=1.5;"
            f"fontSize=10;labelBackgroundColor=#FFFFFF;{'dashed=1;' if dashed else ''}{'startArrow=block;startFill=1;' if both else ''}",
            label,
            edge=True,
            src=s,
            tgt=t,
            points=points,
        )

    def text(self, label, x, y, w=300, h=24, size=11, bold=False, color="#212529", align="left"):
        return self.add(
            f"text;html=1;whiteSpace=wrap;align={align};verticalAlign=middle;fontSize={size};fontColor={color};"
            f"{'fontStyle=1;' if bold else ''}",
            label,
            x,
            y,
            w,
            h,
        )

    def legend(self, x, y):
        self.text("Legend", x, y, 120, 20, 12, True)
        for i, (c, t) in enumerate(
            [
                (OURS, "Built in this repo"),
                (SAAS, "Outside service (Google, Meta)"),
                (DATA, "Data store / queue"),
                (INFRA, "GCP / hosting / CI"),
            ]
        ):
            self.add(
                f"rounded=1;html=1;fillColor={FILL[c]};strokeColor={c};strokeWidth=1.5;", "", x, y + 26 + i * 22, 16, 14
            )
            self.text(t, x + 24, y + 21 + i * 22, 170, 22, 11)

    def xml(self):
        edges = [c for c in self.cells if 'edge="1"' in c]
        others = [c for c in self.cells if 'edge="1"' not in c]
        body = '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(edges + others)
        return (
            f'<diagram id="{self.key}" name="{escape(self.name)}"><mxGraphModel dx="{self.w}" dy="{self.h}" grid="1" gridSize="10" '
            f'guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{self.w}" '
            f'pageHeight="{self.h}" math="0" shadow="0"><root>{body}</root></mxGraphModel></diagram>'
        )

    def gcp(self, shape, label, x, y, color=INFRA, size=50):
        return self.icon(f"mxgraph.gcp2.{shape};aspect=fixed", label, x, y, color, size, size)


pages = []

# ---------- 1. System context ----------
p = Page("ctx", "1 System context", 1400, 780)
p.title("System context (C4 level 1)", "Who uses the attribution stack and which outside systems it talks to")
visitor = p.person("Site visitor", 90, 330)
mkt = p.person("Marketing team", 1240, 250)
lead = p.person("Leadership", 1240, 460)
eng = p.person("Analytics engineer", 640, 650)
sys_ = p.box(
    "<b>Marketing Attribution Stack</b><br>collect events, load ad spend,<br>attribute conversions, ROAS / CAC",
    480,
    300,
    340,
    120,
    OURS,
    size=13,
)
sgtm = p.box("<b>Server-side GTM</b><br>GA4 client + tags", 200, 140, 190, 60, SAAS)
ga4 = p.box("<b>GA4</b><br>Measurement Protocol,<br>BigQuery export", 470, 120, 170, 70, SAAS)
meta = p.box("<b>Meta</b><br>Conversions API,<br>Marketing API", 680, 120, 170, 70, SAAS)
gads = p.box("<b>Google Ads API</b><br>v26, GAQL", 230, 560, 170, 60, SAAS)
looker = p.box("<b>Looker Studio</b>", 1000, 260, 150, 50, SAAS)
tab = p.box("<b>Tableau</b>", 1000, 470, 150, 50, SAAS)
p.arrow(visitor, sgtm, "1. gtag hits", points=[(105, 170)])
p.arrow(visitor, sys_, "1. or attrib.js, HTTPS")
p.arrow(sgtm, sys_, "2. forwarder tag", points=[(295, 340)])
p.arrow(sys_, ga4, "3. MP events (consent)")
p.arrow(sys_, meta, "3. CAPI events, spend")
p.arrow(sys_, gads, "4. daily spend", points=[(520, 590)])
p.arrow(sys_, looker, "BigQuery marts", points=[(900, 340), (900, 285)])
p.arrow(sys_, tab, "BigQuery / .hyper", points=[(900, 390), (900, 495)])
p.arrow(looker, mkt, "daily ROAS, CAC")
p.arrow(tab, lead, "monthly CAC")
p.arrow(eng, sys_, "dbt models, config, DLQ", points=[(655, 520)])
p.legend(1000, 600)
pages.append(p)

# ---------- 2. Containers ----------
p = Page("con", "2 Containers", 1560, 900)
p.title("Containers (C4 level 2)", "One image, four roles. Numbers follow one event; letters follow the daily job")
p.group("attrib (Cloud Run, one image)", 300, 90, 900, 640, OURS)
col = p.box(
    "<b>Collector</b><br>FastAPI, POST /v1/events<br>stream keys, CORS, rate limit<br>validate, hash, dedupe",
    340,
    140,
    230,
    100,
    OURS,
)
q = p.queue("Pub/Sub topic <b>events</b><br>3 push subscriptions", 640, 160, 220, 60)
dlq = p.queue("Pub/Sub <b>events-dlq</b><br>after 5 attempts", 640, 290, 220, 56)
wk = p.box("<b>Worker</b><br>POST /push/{destination}<br>warehouse, ga4, meta", 930, 140, 230, 100, OURS)
fs = p.db("Firestore<br>delivery log<br>TTL 3 days", 1010, 290, 150, 80)
bq = p.db("<b>BigQuery</b><br>raw, staging,<br>intermediate, marts", 620, 450, 190, 100)
job = p.box("<b>Pipeline job</b><br>spend, dbt build,<br>Markov, dbt marts", 340, 440, 210, 90, OURS)
rep = p.box("<b>Reports API</b><br>GET /v1/reports/{name}<br>cache per data version, ETag", 930, 450, 230, 90, OURS)
sec = p.box("Secret Manager<br>tokens, keys", 340, 620, 200, 50, INFRA)
sch = p.box("Cloud Scheduler<br>06:30 daily", 620, 620, 190, 50, INFRA)
browser = p.box("Browser / sGTM", 60, 160, 160, 60, SAAS)
ga4 = p.box("GA4 MP", 1300, 120, 150, 44, SAAS)
meta = p.box("Meta CAPI", 1300, 200, 150, 44, SAAS)
ads = p.box("Google Ads API<br>Meta Insights API", 60, 450, 170, 60, SAAS)
ga4x = p.box("GA4 BigQuery<br>export", 60, 560, 170, 50, SAAS)
bi = p.box("Looker Studio,<br>Tableau", 1300, 460, 150, 60, SAAS)
p.arrow(browser, col, "1. HTTPS JSON / beacon")
p.arrow(col, q, "2. publish")
p.arrow(q, wk, "3. push, OIDC")
p.arrow(wk, ga4, "4. HTTPS", points=[(1230, 160), (1230, 142)])
p.arrow(wk, meta, "4. HTTPS", points=[(1230, 210), (1230, 222)])
p.arrow(wk, fs, "claim / mark sent")
p.arrow(wk, bq, "4. insertAll (insertId)", points=[(950, 420), (715, 420)])
p.arrow(q, dlq, "max attempts", color="#C92A2A", dashed=True)
p.arrow(sch, job, "A. run job", points=[(715, 600), (445, 600)])
p.arrow(ads, job, "B. REST, OAuth")
p.arrow(ga4x, bq, "events_*", points=[(260, 585), (260, 705), (840, 705), (840, 515)])
p.arrow(job, bq, "C. dbt")
p.arrow(rep, bq, "query marts", points=[(880, 495), (880, 500)])
p.arrow(bi, bq, "BigQuery connector", points=[(1375, 580), (870, 580), (870, 530)])
p.arrow(sec, job, "env", dashed=True)
p.legend(1300, 640)
pages.append(p)

# ---------- 3. Deployment (GCP) ----------
p = Page("dep", "3 Deployment (GCP)", 1560, 900)
p.title(
    "Deployment: Google Cloud, europe-west3",
    "Serverless, scale to zero except collector (min 1) and sGTM (min 2). Terraform: deploy/terraform",
)
p.group("GCP project", 230, 90, 1080, 720, INFRA, dashed=False)
p.group("Cloud Run, europe-west3", 260, 125, 560, 405, INFRA)
c1 = p.gcp("cloud_run", "attrib-collector<br>public, 1-20 inst.", 300, 180, OURS)
c2 = p.gcp("cloud_run", "sgtm (official image)<br>public, 2-10 inst.", 470, 180, SAAS)
c3 = p.gcp("cloud_run", "sgtm-preview", 640, 180, SAAS)
c4 = p.gcp("cloud_run", "attrib-worker<br>IAM: push SA only", 300, 340, OURS)
c5 = p.gcp("cloud_run", "attrib-reports<br>API key", 470, 340, OURS)
c6 = p.gcp("cloud_run", "attrib-pipeline<br>Cloud Run job, 2 vCPU", 640, 340, OURS)
ps = p.gcp("cloud_pubsub", "Pub/Sub: events,<br>events-dlq", 900, 180, DATA)
fsd = p.gcp("cloud_firestore", "Firestore (TTL)", 1060, 360, DATA)
bqd = p.gcp("bigquery", "BigQuery EU", 900, 360, DATA)
sm = p.gcp("key_management_service", "Secret Manager<br>9 secrets", 1060, 180, INFRA)
sc = p.gcp("cloud_scheduler", "Cloud Scheduler", 300, 600, INFRA)
ar = p.gcp("container_registry", "Artifact Registry<br>keep 10 images", 470, 600, INFRA)
mon = p.gcp("stackdriver", "Monitoring: DLQ, backlog,<br>5xx SLO, uptime", 640, 600, INFRA)
ga = p.gcp("google_analytics", "GA4 property", 900, 600, SAAS)
ds = p.gcp("data_studio", "Looker Studio", 1060, 600, SAAS)
users = p.person("Visitors", 100, 200)
gh = p.icon("mxgraph.azure.github_code", "GitHub Actions:<br>tests, Trivy, terraform", 90, 600, INFRA)
p.arrow(users, c1, "HTTPS 443")
p.arrow(users, c2, "HTTPS 443", points=[(115, 158), (495, 158)])
p.arrow(c1, ps, "publish", points=[(325, 174), (925, 174)])
p.arrow(ps, c4, "push OIDC", points=[(925, 300), (325, 300)])
p.arrow(c4, bqd, "insertAll", points=[(270, 385), (270, 500), (860, 500), (860, 385)])
p.arrow(c4, fsd, "delivery log", points=[(270, 385), (270, 515), (1180, 515), (1180, 385)])
p.arrow(c6, bqd, "dbt, loads")
p.arrow(sc, c6, "06:30", points=[(325, 560), (665, 560)])
p.arrow(gh, ar, "docker push", points=[(115, 700), (495, 700)])
p.arrow(ga, bqd, "daily export")
p.arrow(ds, bqd, "", points=[(1085, 560), (940, 560)])
p.text(
    "Least privilege: one service account per role (collector publishes only; worker writes raw only;<br>pipeline writes attrib_*; reports reads marts). Secrets as env from Secret Manager, never in state.",
    260,
    740,
    1000,
    40,
)
p.legend(1340, 110)
pages.append(p)

# ---------- 4. Data flow ----------
p = Page("dfd", "4 Data flow", 1600, 820)
p.title(
    "Data flow",
    "Raw events keep the GA4 export shape, so the same dbt models run on a real export and on collector data",
)
src1 = p.box("Collector events<br>(consented)", 50, 140, 160, 56, OURS)
src2 = p.box("GA4 export<br>events_*", 50, 240, 160, 50, SAAS)
src3 = p.box("Google Ads + Meta<br>daily spend", 50, 420, 160, 56, SAAS)
q = p.queue("Pub/Sub<br>warehouse sub", 260, 140, 140, 56)
raw = p.db("raw.events<br>partition day", 450, 170, 140, 80)
spend = p.db("raw.ad_spend<br>replace window", 450, 400, 140, 80)
stg = p.box("stg_ga4__events<br>dedupe event_id,<br>incremental 3 days", 650, 160, 170, 80, DATA)
stgs = p.box("stg_ads__spend<br>fx to EUR", 650, 410, 170, 60, DATA)
idn = p.box("int_identity<br>device to person", 870, 90, 170, 50, DATA)
ses = p.box("int_sessions<br>source, channel", 870, 170, 170, 50, DATA)
conv = p.box("int_conversions<br>first purchase flag", 870, 250, 170, 50, DATA)
tp = p.box("int_touchpoints<br>30-day lookback", 1090, 170, 170, 50, DATA)
jr = p.box("int_journeys<br>paths", 1090, 280, 170, 50, DATA)
rules = p.box("int_attribution_rules<br>6 rule models", 1090, 90, 170, 50, DATA)
mk = p.box("Markov (Python)<br>removal effects", 1090, 380, 170, 56, OURS)
fa = p.box("fct_attribution<br>7 models", 1320, 130, 170, 50, DATA)
fd = p.box("fct_channel_daily<br>spend + credit", 1320, 260, 170, 50, DATA)
fc = p.box("fct_cac_monthly", 1320, 360, 170, 44, DATA)
out = p.box("Looker Studio, Tableau,<br>Reports API (cached)", 1320, 480, 170, 60, SAAS)
p.arrow(src1, q, "1")
p.arrow(q, raw, "2 insertAll", points=[(425, 168), (425, 200)])
p.arrow(src2, raw, "", points=[(330, 265), (330, 230)])
p.arrow(src3, spend, "A delete + insert")
p.arrow(raw, stg, "3")
p.arrow(spend, stgs, "B")
p.arrow(stg, idn, "", points=[(845, 200), (845, 115)])
p.arrow(stg, ses)
p.arrow(stg, conv, "", points=[(845, 200), (845, 275)])
p.arrow(ses, tp)
p.arrow(conv, tp, "", points=[(1070, 275), (1070, 205)])
p.arrow(tp, rules, "4")
p.arrow(ses, jr, "", points=[(1052, 210), (1052, 305)])
p.arrow(jr, mk, "5 paths")
p.arrow(rules, fa)
p.arrow(mk, fa, "6 shares", points=[(1280, 408), (1280, 155)])
p.arrow(fa, fd)
p.arrow(stgs, fd, "C spend", points=[(1302, 455), (1302, 285)])
p.arrow(fd, fc)
p.arrow(fc, out, "7")
p.text("Local and CI: the same flow on a Parquet lake (events/, spend/, markov/) read by dbt-duckdb.", 50, 600, 900, 24)
p.legend(50, 650)
pages.append(p)

# ---------- 5. Sequence ----------
p = Page("seq", "5 Sequence: event delivery", 1500, 920)
p.title("Sequence: one purchase event, with the failure path", "At-least-once delivery, exactly-once effect")
lanes = [
    ("Browser", SAAS),
    ("Collector", OURS),
    ("Pub/Sub", DATA),
    ("Worker", OURS),
    ("Firestore", DATA),
    ("Meta CAPI", SAAS),
    ("BigQuery", DATA),
]
xs = {}
for i, (name, color) in enumerate(lanes):
    x = 60 + i * 200
    xs[name] = x + 70
    p.box(f"<b>{name}</b>", x, 80, 140, 40, color)
    p.add(f"endArrow=none;dashed=1;html=1;strokeColor={GREY};", edge=True, points=[(x + 70, 120), (x + 70, 900)])
    p.cells[-1] = p.cells[-1].replace(
        '<mxGeometry relative="1" as="geometry">',
        f'<mxGeometry relative="1" as="geometry"><mxPoint x="{x + 70}" y="120" as="sourcePoint"/><mxPoint x="{x + 70}" y="900" as="targetPoint"/>',
    )


def m(a, b, y, label, ret=False, color="#212529"):
    x1, x2 = xs[a], xs[b]
    style = f"html=1;endArrow={'open' if ret else 'block'};endFill={0 if ret else 1};strokeColor={color};fontSize=10;labelBackgroundColor=#FFFFFF;{'dashed=1;' if ret else ''}"
    cid = p.id()
    p.cells.append(
        f'<mxCell id="{cid}" value="{escape(label)}" style="{style}" parent="1" edge="1"><mxGeometry relative="1" as="geometry">'
        f'<mxPoint x="{x1}" y="{y}" as="sourcePoint"/><mxPoint x="{x2}" y="{y}" as="targetPoint"/></mxGeometry></mxCell>'
    )


m("Browser", "Collector", 160, "1. POST /v1/events (event_id, consent)")
m("Collector", "Collector", 160, "")
p.text("2. validate, hash email, truncate IP,<br>drop recent duplicate", xs["Collector"] + 10, 175, 260, 36, 10)
m("Collector", "Pub/Sub", 230, "3. publish")
m("Collector", "Browser", 260, "4. 202 accepted", ret=True)
m("Pub/Sub", "Worker", 310, "5. push /push/warehouse")
m("Worker", "BigQuery", 340, "6. insertAll, insertId = event_id")
m("Worker", "Pub/Sub", 370, "7. 204 ack", ret=True)
m("Pub/Sub", "Worker", 420, "8. push /push/meta")
m("Worker", "Firestore", 450, "9. claim (meta, event_id)")
m("Worker", "Meta CAPI", 480, "10. POST /v27.0/{pixel}/events")
m("Meta CAPI", "Worker", 510, "11. 200 events_received", ret=True)
m("Worker", "Firestore", 540, "12. mark sent")
m("Worker", "Pub/Sub", 570, "13. 204 ack", ret=True)
p.group("Failure path", 40, 600, 1420, 290, "#C92A2A")
m("Pub/Sub", "Worker", 650, "a. push /push/meta", color="#C92A2A")
m("Worker", "Meta CAPI", 680, "b. POST", color="#C92A2A")
m("Meta CAPI", "Worker", 710, "c. 400 code 613 (throttled) or timeout", ret=True, color="#C92A2A")
m("Worker", "Firestore", 740, "d. release claim", color="#C92A2A")
m("Worker", "Pub/Sub", 770, "e. 503: redeliver, backoff 10 s to 600 s", ret=True, color="#C92A2A")
p.text(
    "f. after 5 attempts Pub/Sub moves the message to events-dlq; alert fires.<br>g. permanent error (code 100, bad payload): worker publishes to events-dlq itself and acks.<br>h. duplicate push after a crash: claim says sent, worker acks without sending.",
    80,
    800,
    900,
    70,
    11,
)
pages.append(p)

# ---------- 6. Use cases ----------
p = Page("use", "6 Use cases", 1400, 820)
p.title("Use cases", "Actors and what each can do")
p.group("Marketing Attribution Stack", 380, 90, 640, 540, OURS, dashed=False)
actors = {
    "Marketing team": (120, 180),
    "Leadership": (120, 470),
    "Analytics engineer": (1200, 180),
    "Scheduler": (1200, 470),
}
aid = {k: p.person(k, x, y) for k, (x, y) in actors.items()}


def uc(text, x, y):
    return p.add(
        "ellipse;html=1;whiteSpace=wrap;fillColor=#FFF4E6;strokeColor=#D9480F;fontSize=11;", text, x, y, 220, 50
    )


cases = [
    ("Compare channels by ROAS and CPA", 420, 130, ["Marketing team"]),
    ("Check campaign spend vs revenue", 420, 200, ["Marketing team"]),
    ("Switch attribution model", 420, 310, ["Marketing team", "Leadership"]),
    ("See CAC trend per channel", 420, 400, ["Leadership"]),
    ("Pull reports as JSON (API key)", 420, 470, ["Leadership"]),
    ("Configure streams, keys, accounts", 760, 130, ["Analytics engineer"]),
    ("Change models, lookback, half-life", 760, 200, ["Analytics engineer"]),
    ("Inspect and replay dead letters", 760, 270, ["Analytics engineer"]),
    ("Backfill spend for a date range", 760, 340, ["Analytics engineer"]),
    ("Load spend, build dbt, run Markov", 760, 470, ["Scheduler"]),
    ("Compact lake files (local)", 760, 540, ["Scheduler"]),
]
for text, x, y, who in cases:
    u = uc(text, x, y)
    for a in who:
        p.add(f"endArrow=none;html=1;strokeColor={GREY};", edge=True, src=aid[a], tgt=u)
pages.append(p)

# ---------- 7. Modules ----------
p = Page("mod", "7 Modules", 1560, 900)
p.title(
    "Modules and classes (C4 level 4)",
    "Hexagonal: domain has no framework or I/O and is used by every layer; use cases depend on ports; container.py picks adapters",
)


def cls(title, members, x, y, color, w=250):
    h = 30 + 16 * len(members)
    cid = p.add(
        f"swimlane;fontStyle=1;childLayout=stackLayout;horizontal=1;startSize=26;fillColor={FILL.get(color, '#fff')};"
        f"strokeColor={color};html=1;fontSize=12;",
        title,
        x,
        y,
        w,
        h,
    )
    p.add(
        "text;html=1;align=left;verticalAlign=top;spacingLeft=6;fontSize=10;whiteSpace=wrap;",
        "<br>".join(members),
        0,
        26,
        w,
        h - 26,
        parent=cid,
    )
    return cid


gdom = p.group("domain/ (pure)", 40, 90, 560, 380, OURS)
cls(
    "events.py",
    ["CollectEvent, Consent, UserData", "EnrichedEvent (queue v1)", "TrafficSource, HashedUserData"],
    60,
    130,
    OURS,
)
cls(
    "enrich.py",
    ["enrich(event, stream, ctx)", "hash_user_data, truncate_ip", "event_time_us (72 h clamp)"],
    330,
    130,
    OURS,
)
cls("ga4_row.py", ["to_ga4_row: GA4 export shape"], 60, 260, OURS)
cls("attribution.py", ["Model (6 rules), Touch", "credits(model, path)"], 330, 260, OURS)
cls("markov.py", ["PathCount, ChannelEffect", "markov_attribution(paths)"], 60, 360, OURS)
cls("spend.py", ["SpendRow, SpendWindow, Platform"], 330, 370, OURS)
gports = p.group("ports.py (interfaces)", 640, 90, 300, 380, DATA)
cls(
    "Protocols",
    [
        "EventQueue.publish",
        "DeadLetterSink.dead_letter",
        "DeliveryLog.claim / mark_sent",
        "EventSink.write_events",
        "SpendSource.fetch",
        "SpendStore.replace_spend",
        "Destination.wants / send",
        "AttributionStore",
        "ReportReader",
    ],
    660,
    130,
    DATA,
    260,
)
gapp = p.group("app/ (use cases)", 980, 90, 540, 380, OURS)
cls("collect.Collector", ["validate, RecentIds, enrich, publish"], 1000, 130, OURS)
cls("deliver", ["warehouse_handler", "destination_handler", "Outcome: done, skipped, retry, dead"], 1260, 130, OURS)
cls("spend.ingest_spend", ["windows, default_range", "per-account errors"], 1000, 260, OURS)
cls("pipeline.run_pipeline", ["dbt base, markov, dbt marts"], 1260, 260, OURS)
cls("reports.ReportService", ["cache-aside, per-key lock"], 1000, 370, OURS)
cls("worker_loop", ["run_once, run_forever"], 1260, 370, OURS)
gad = p.group("adapters/", 40, 510, 1100, 340, INFRA)
cls("local_queue.LocalQueue", ["SQLite WAL: queue, DLQ,", "delivery log"], 60, 550, INFRA)
cls("pubsub.PubSubQueue", ["publish, dead_letter"], 330, 550, INFRA)
cls("firestore_log", ["FirestoreDeliveryLog"], 600, 550, INFRA)
cls("lake.Lake", ["Parquet events, spend, markov"], 870, 550, INFRA)
cls("bigquery_wh", ["BigQueryWarehouse"], 60, 680, INFRA)
cls("ga4_mp / meta_capi", ["Ga4Destination", "MetaCapiDestination"], 330, 680, INFRA)
cls("google_ads / meta_ads", ["GoogleAdsSpend, OAuthToken", "MetaAdsSpend"], 600, 680, INFRA)
cls("duckdb_marts", ["DuckDbMarts (read only)"], 870, 680, INFRA)
ghttp = p.group("http/ + entry points", 1180, 510, 340, 340, OURS)
cls(
    "http",
    ["collector.create_app", "worker.create_app", "reports.create_app", "common: problem+json"],
    1200,
    550,
    OURS,
    300,
)
cls("container.py / main.py / cli.py", ["wire(settings) per mode", "ASGI factories, Typer CLI"], 1200, 700, OURS, 300)
p.arrow(gapp, gports, "depends on")
p.arrow(gad, gports, "implements", points=[(790, 495)])
p.arrow(ghttp, gapp, "calls")
pages.append(p)

# ---------- 8. ERD ----------
p = Page("erd", "8 ERD", 1660, 800)
p.title("Data model (warehouse)", "Raw tables (left), dbt models (right). PK in bold, FK in italics")


def table(title, fields, x, y, color, w=250):
    h = 26 + 16 * len(fields)
    cid = p.add(
        f"swimlane;fontStyle=1;startSize=26;fillColor={FILL.get(color, '#fff')};strokeColor={color};html=1;fontSize=12;",
        title,
        x,
        y,
        w,
        h,
    )
    p.add(
        "text;html=1;align=left;verticalAlign=top;spacingLeft=6;fontSize=10;whiteSpace=wrap;",
        "<br>".join(fields),
        0,
        26,
        w,
        h - 26,
        parent=cid,
    )
    return cid


ev = table(
    "raw.events (GA4 export shape)",
    [
        "event_date, event_timestamp",
        "event_name",
        "event_params[] (key, value)",
        "user_id, user_pseudo_id",
        "collected_traffic_source",
        "session_traffic_source_last_click",
        "ecommerce, privacy_info, device",
    ],
    40,
    100,
    DATA,
)
sp = table(
    "raw.ad_spend",
    [
        "<b>platform, account_id,</b>",
        "<b>campaign_id, date</b>",
        "campaign_name, currency, cost",
        "impressions, clicks",
        "platform_conversions",
    ],
    40,
    420,
    DATA,
)
mkv = table(
    "raw.attribution_markov",
    ["<b>channel</b>", "removal_effect, share", "conversion_probability", "journeys, computed_at"],
    40,
    620,
    DATA,
)
st = table(
    "stg_ga4__events",
    [
        "<b>event_id</b>",
        "event_ts, event_day",
        "user_pseudo_id, ga_session_id",
        "utm_*, gclid, gads_campaign_id",
        "revenue, currency, transaction_id",
    ],
    360,
    100,
    DATA,
)
idt = table("int_identity", ["<b>user_pseudo_id</b>", "user_key, is_known"], 360, 330, DATA)
se = table(
    "int_sessions",
    ["<b>session_key</b>", "<i>user_key</i>", "session_start_ts", "source, medium, campaign_id", "channel"],
    690,
    100,
    DATA,
)
cv = table(
    "int_conversions",
    [
        "<b>conversion_id</b>",
        "<i>user_key</i>, <i>session_key</i>",
        "conversion_ts, revenue_reporting",
        "is_new_customer",
    ],
    690,
    330,
    DATA,
)
jrt = table("int_journeys", ["<b>journey_id</b>", "<i>user_key</i>, converted", "path, touches"], 690, 540, DATA)
tpt = table(
    "int_touchpoints",
    ["<b>conversion_id, touch_index</b>", "<i>session_key</i>, channel", "campaign_id, days_before"],
    1010,
    100,
    DATA,
)
fat = table(
    "fct_attribution",
    [
        "<b>conversion_id, touch_index, model</b>",
        "credit, revenue_credit",
        "new_customer_credit",
        "channel, campaign_id",
    ],
    1010,
    330,
    DATA,
    270,
)
dct = table(
    "dim_campaign", ["<b>campaign_id</b>", "platform, account_id", "campaign_name, channel"], 1340, 100, DATA, 240
)
fdt = table(
    "fct_channel_daily",
    [
        "<b>day, model, channel, campaign_id</b>",
        "spend, clicks, impressions",
        "conversions, revenue, new_customers",
        "platform, campaign_name",
    ],
    1340,
    330,
    DATA,
    240,
)
p.arrow(ev, st, "flatten")
p.arrow(st, idt, "")
p.arrow(idt, se, "user_key", points=[(650, 351), (650, 180)])
p.arrow(idt, cv, "user_key")
p.arrow(se, jrt, "", points=[(670, 240), (670, 580)])
p.arrow(se, tpt, "session_key")
p.arrow(cv, tpt, "conversion_id", points=[(975, 370), (975, 180)])
p.arrow(tpt, fat, "")
p.arrow(mkv, fat, "channel", points=[(1145, 690)])
p.arrow(fat, fdt, "sum")
p.arrow(sp, dct, "campaign_id", points=[(1620, 470), (1620, 140)])
p.arrow(dct, fdt, "campaign_id")
pages.append(p)

# ---------- 9. State machines ----------
p = Page("st", "9 State machines", 1500, 760)
p.title("State machines", "Top: one queue message per destination. Bottom: the daily pipeline run")


def state(label, x, y, color=OURS, w=150):
    return p.add(
        f"rounded=1;arcSize=30;html=1;whiteSpace=wrap;fillColor={FILL[color]};strokeColor={color};fontSize=11;",
        label,
        x,
        y,
        w,
        50,
    )


start = p.add("ellipse;html=1;fillColor=#212529;strokeColor=none;", "", 50, 215, 20, 20)
pub = state("Published", 120, 200)
lease = state("Leased<br>(ack deadline 60 s)", 330, 200)
sent = state("Done / skipped<br>(acked)", 560, 80, DATA)
retry = state("Waiting retry<br>10 s to 600 s", 560, 270)
dead = state("Dead letter", 800, 270, INFRA)
claim = state("Claimed<br>(GA4, Meta)", 330, 340)
p.arrow(start, pub)
p.arrow(pub, lease, "delivered")
p.arrow(lease, sent, "2xx", points=[(405, 105)])
p.arrow(lease, retry, "503 / timeout", points=[(470, 295)])
p.arrow(retry, lease, "backoff over", points=[(635, 250), (440, 250)])
p.arrow(retry, dead, "attempt 5")
p.arrow(lease, dead, "permanent error", points=[(455, 180), (875, 180)], color="#C92A2A")
p.arrow(lease, claim, "claim ok", points=[(380, 295), (380, 320)])
p.arrow(claim, sent, "sent, mark", points=[(750, 365), (750, 105)])
p.arrow(dead, pub, "requeue (manual)", dashed=True, points=[(875, 440), (195, 440)])
s0 = p.add("ellipse;html=1;fillColor=#212529;strokeColor=none;", "", 50, 545, 20, 20)
r1 = state("Spend loading<br>(errors reported)", 110, 530)
r2 = state("dbt base build<br>+ tests", 320, 530)
r3 = state("Markov", 530, 530)
r4 = state("dbt marts build<br>+ tests", 740, 530)
r5 = state("Succeeded<br>new data version", 960, 530, DATA)
r6 = state("Failed<br>alert, rerun", 740, 650, INFRA)
p.arrow(s0, r1)
p.arrow(r1, r2)
p.arrow(r2, r3, "ok")
p.arrow(r3, r4)
p.arrow(r4, r5, "ok")
p.arrow(r2, r6, "test fails", points=[(395, 675)], color="#C92A2A")
p.arrow(r4, r6, "test fails", color="#C92A2A")
p.legend(1200, 90)
pages.append(p)

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(
    '<mxfile host="generate_diagrams.py">' + "".join(pg.xml() for pg in pages) + "</mxfile>\n", encoding="utf-8"
)
print(f"wrote {OUT} ({len(pages)} pages)")
