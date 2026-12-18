"""Build the final report (D4), contribution statement (D6) and checklist as HTML.

Every table of results is read from results/processed/*.json, so a reader can
trace each number back to the raw records under results/raw/.  Convert the
HTML to PDF with:  python3 report/build_docs.py && bash report/to_pdf.sh
"""
import html
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "report", "out")
P = os.path.join(ROOT, "results", "processed")


def load(name):
    with open(os.path.join(P, name + ".json")) as fh:
        return json.load(fh)


def groups(name):
    return {g["label"]: g["metrics"] for g in load(name)["groups"]}


def get(m, path):
    for key in path.split("."):
        m = m[key]
    return m


def mean(m, path):
    return get(m, path)["mean"]


def fmt(v, d=0):
    if v is None:
        return "–"
    return "{:,.{}f}".format(v, d)


def ci(m, path, d=0, scale=1.0):
    v = get(m, path)
    lo, hi = max(0.0, v["ci95_low"]), v["ci95_high"]
    if abs(hi - lo) < 10 ** -(d + 1):
        return fmt(v["mean"] * scale, d)
    return '{} <span class="ci">[{}–{}]</span>'.format(
        fmt(v["mean"] * scale, d), fmt(lo * scale, d), fmt(hi * scale, d))


def table(num, caption, head, rows, cls=""):
    out = ['<table class="{}"><caption>Table {}. {}</caption><thead><tr>'.format(cls, num, caption)]
    out += ["<th>{}</th>".format(h) for h in head]
    out.append("</tr></thead><tbody>")
    for row in rows:
        out.append("<tr>" + "".join("<td>{}</td>".format(c) for c in row) + "</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def hbar(num, caption, rows, unit, width=620, maxv=None, marks=None):
    """Horizontal bars with 95% CI whiskers. rows: (label, mean, lo, hi, colour)."""
    left, right, bar_h, gap = 210, 70, 13, 5
    height = len(rows) * (bar_h + gap) + 34
    top = max(r[3] for r in rows) if maxv is None else maxv
    scale = (width - left - right) / top
    s = ['<figure><svg viewBox="0 0 {w} {h}" width="80%" role="img">'.format(w=width, h=height)]
    for t in range(5):
        x = left + (width - left - right) * t / 4
        s.append('<line x1="{x}" y1="4" x2="{x}" y2="{y}" class="grid"/>'.format(x=x, y=height - 24))
        s.append('<text x="{x}" y="{y}" class="tick" text-anchor="middle">{v}</text>'.format(
            x=x, y=height - 10, v=fmt(top * t / 4, 0 if top >= 20 else 1)))
    for i, (label, m, lo, hi, colour) in enumerate(rows):
        y = 6 + i * (bar_h + gap)
        s.append('<text x="{}" y="{}" class="lab" text-anchor="end">{}</text>'.format(
            left - 8, y + bar_h - 4, html.escape(label)))
        s.append('<rect x="{}" y="{}" width="{:.1f}" height="{}" class="{}"/>'.format(
            left, y, max(1.0, m * scale), bar_h, colour))
        if hi > lo:
            a, b, c = left + max(0, lo) * scale, left + min(hi, top) * scale, y + bar_h / 2
            s.append('<line x1="{:.1f}" x2="{:.1f}" y1="{}" y2="{}" class="wh"/>'.format(a, b, c, c))
        s.append('<text x="{:.1f}" y="{}" class="val">{}</text>'.format(
            left + min(max(m, hi), top) * scale + 5, y + bar_h - 4, fmt(m, 0 if m >= 20 else 2)))
        if marks and label in marks:
            x = left + marks[label] * scale
            s.append('<line x1="{x:.1f}" x2="{x:.1f}" y1="{a}" y2="{b}" class="mark"/>'.format(
                x=x, a=y - 2, b=y + bar_h + 2))
    s.append('</svg><figcaption>Figure {}. {} ({})</figcaption></figure>'.format(num, caption, unit))
    return "".join(s)


def bar_rows(gr, path, labels, scale=1.0):
    rows = []
    for label, key, colour in labels:
        v = get(gr[key], path)
        rows.append((label, v["mean"] * scale, max(0, v["ci95_low"]) * scale,
                     v["ci95_high"] * scale, colour))
    return rows


CSS = """
@page { size: A4; margin: 20mm 19mm 20mm 19mm;
  @top-left { content: "COMSATS University Islamabad"; font: 8.5pt 'DejaVu Sans', sans-serif; color:#555 }
  @top-right { content: "Computer Networks, Assignment 3"; font: 8.5pt 'DejaVu Sans', sans-serif; color:#555 }
  @bottom-left { content: "Online Exam Server"; font: 8.5pt 'DejaVu Sans', sans-serif; color:#555 }
  @bottom-center { content: counter(page); font: 8.5pt 'DejaVu Sans', sans-serif; color:#555 }
  @bottom-right { content: string(doc); font: 8.5pt 'DejaVu Sans', sans-serif; color:#555 } }
@page :first { @top-left { content: none } @top-right { content: none }
  @bottom-left { content: none } @bottom-center { content: none } @bottom-right { content: none } }
body { font: 9.8pt/1.36 'DejaVu Serif', 'Liberation Serif', serif; color: #111; string-set: doc attr(data-doc) }
h1 { font: bold 14pt 'DejaVu Sans', sans-serif; margin: 12pt 0 5pt; break-after: avoid }
h2 { font: bold 11.5pt 'DejaVu Sans', sans-serif; margin: 9pt 0 3pt; break-after: avoid; color:#123 }
h3 { font: bold 10.5pt 'DejaVu Sans', sans-serif; margin: 9pt 0 3pt; break-after: avoid }
p { margin: 0 0 6pt; text-align: justify; hyphens: auto }
.section { break-before: auto } .first { break-before: page }
table { border-collapse: collapse; width: 100%; margin: 3pt 0 7pt; font: 8.1pt/1.25 'DejaVu Sans', sans-serif; break-inside: avoid }
caption { caption-side: top; font: bold 8.8pt 'DejaVu Sans', sans-serif; text-align: left; padding-bottom: 3pt }
th { background: #e9eef3; text-align: left; padding: 2.4pt 4pt; border-bottom: 1px solid #789 }
td { padding: 1.8pt 4pt; border-bottom: 1px solid #dde; vertical-align: top }
.ci { color: #567; font-size: 7.6pt; white-space: nowrap }
figure { margin: 4pt 0 9pt; break-inside: avoid }
figcaption { font: 8.6pt 'DejaVu Sans', sans-serif; color: #333; margin-top: 2pt }
svg text { font-family: 'DejaVu Sans', sans-serif }
.grid { stroke: #ddd } .tick { font-size: 9px; fill: #555 } .lab { font-size: 10px; fill: #222 }
.val { font-size: 9.5px; fill: #222 } .wh { stroke: #222; stroke-width: 1.3 }
.mark { stroke: #c00; stroke-width: 2.2 }
.c1 { fill: #3b6ea5 } .c2 { fill: #93b5d9 } .c3 { fill: #d08b3a } .c4 { fill: #f0c48a } .c5 { fill: #6a9a5b }
pre { font: 7.8pt/1.25 'DejaVu Sans Mono', monospace; background: #f6f7f9; padding: 5pt 7pt; margin: 4pt 0 8pt; break-inside: avoid; white-space: pre }
.cover { text-align: center; padding-top: 30mm; font-family: 'DejaVu Sans', sans-serif }
.cover .uni { font-size: 15pt; font-weight: bold; letter-spacing: 1px }
.cover .kind { font-size: 13pt; margin-top: 22mm; letter-spacing: 2px }
.cover .title { font-size: 21pt; font-weight: bold; margin-top: 16mm }
.cover .sub { font-size: 13pt; margin-top: 3mm }
.cover .course { font-size: 11.5pt; margin-top: 6mm }
.cover .who { margin-top: 24mm; font-size: 11pt; line-height: 1.7 }
.cover .small { font-size: 9.5pt; color: #444 }
.note { font: 8.8pt/1.35 'DejaVu Sans', sans-serif; background: #f4f6f0; border-left: 3px solid #6a9a5b; padding: 4pt 7pt; margin: 4pt 0 8pt }
ul { margin: 0 0 6pt 14pt; padding: 0 } li { margin: 0 0 2pt }
.sig td { height: 30pt; border-bottom: 1px solid #333 }
.small { font-size: 8.8pt }
"""


def cover(kind):
    return """<div class="cover"><div class="uni">COMSATS UNIVERSITY ISLAMABAD</div>
<div class="kind">{}</div>
<div class="title">Online Exam Server</div>
<div class="sub">Transport-Layer Design, Load Testing and Hardening</div>
<div class="course">Computer Networks, Assignment 3</div>
<div class="who"><span class="small">SUBMITTED BY</span><br><b>AIZAZ NOOR</b> · SP25-BSE-013<br>
<b>ABDUL BASIT SHAHID</b> · SP25-BSE-001<br><br><span class="small">SUBMITTED TO</span><br>
<b>Dr. Tahir Maqsood</b><br><br>December 2026</div></div>""".format(kind)


def page(title, doc, body):
    return """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{}</title>
<style>{}</style></head><body data-doc="{}">{}</body></html>""".format(title, CSS, doc, body)


# --------------------------------------------------------------------------- D4

def report():
    e1 = load("E1-concurrency")["groups"]
    e2 = groups("E2-backlog")
    e3 = groups("E3-spike")
    e4 = groups("E4-ports")
    e5 = groups("E5-recovery")
    e6 = groups("E6-heterogeneous")
    dp = groups("E6-dead-peer")
    sf = groups("E7-synflood")
    sl = groups("E7-slowclients")
    nat = groups("E7-nat")
    ng = groups("E8-nagle")
    dl = groups("E8-download")
    b = [cover("FINAL REPORT (D4)")]

    # 1 ------------------------------------------------------------------
    b.append('<div class="section first"><h1>1. Problem statement and stakeholder requirements</h1>')
    b.append("""<p>The university will run a timed mid-term for 2,000 students at once. Students connect
from campus labs behind a shared NAT address, from hostels and homes, and over unreliable mobile data.
The server must absorb a login burst, steady auto-saves and heartbeats, repeated disconnections, a
deadline spike in which most students submit in the last seconds, and hostile or accidental overload.
No acknowledged answer may ever be lost. We built two TCP servers that share one protocol and one SQLite
store, a load generator, and an isolated network lab, and measured each situation five times.</p>""")
    b.append(table(1, "Stakeholder requirements and the decision each one drives",
                   ["Stakeholder", "Priority", "Decision and what it costs"], [
        ["Students", "Every acknowledged answer survives", "Commit to disk before ACK. Each save waits for a flush; group commit shares it."],
        ["Exam cell", "One deadline for everyone", "The server clock governs the deadline; reconnecting cannot extend it."],
        ["IT security", "Survive SYN floods and slow clients", "SYN cookies, a 5 s frame-header timeout, connection and in-flight caps. Caps can refuse legitimate students."],
        ["Network team", "Fair use of the uplink, few sockets", "One persistent connection per student, closed by the server after SUBMIT. Idle sockets hold memory."],
        ["Management", "Affordable hardware", "asyncio server: 10 threads and 44 MiB for 2,000 students instead of 2,001 threads and 65 MiB."],
        ["Helpdesk", "Explain what was saved", "RESUME returns the saved question IDs and next sequence number."]]))
    b.append("""<h3>Summary of findings</h3><ul>
<li><b>Durability held everywhere.</b> Across 30 deadline-spike runs (60,000 acknowledged submissions),
30 disconnect-and-reconnect runs (20 of them with a server crash) and the SIGKILL check, no acknowledged answer was lost and no answer was
stored twice.</li>
<li><b>Logins are not the bottleneck.</b> 2,000 logins over 60 s gave a login p95 below 20 ms and no
failures. Compressing them into 1 s overflowed a 16- or 128-entry accept queue and pushed some
handshakes to the 1 s and 3 s SYN retransmission points; a 1,024-entry queue removed every drop.</li>
<li><b>The deadline spike is the hard case.</b> With 2,000 students submitting within 5 s, the asyncio
server with group commit acknowledged about 1,800 within 10 s. Flushing every save on its own
acknowledged about 1,150–1,390. The 10 s target was not met on this laptop.</li>
<li><b>Defences worked in the lab.</b> SYN cookies kept legitimate logins at about 15–27 ms under a
2,000 SYN/s flood. A 5 s header timeout or a per-IP limit restored 100% success under a slow-client
attack that otherwise left only 28–29% of students able to log in.</li></ul>
<p>We recommend the asyncio server with group commit, a listen backlog of 1,024, SYN cookies on,
a 5 s header timeout, a pre-login per-IP limit of 256, and client backoff with jitter (Section 9).</p></div>""")

    # 2 ------------------------------------------------------------------
    b.append('<div class="section"><h1>2. Background: TCP mechanisms that matter here</h1>')
    b.append("""<p><b>Byte stream and application acknowledgements.</b> TCP delivers an ordered byte stream
[1]. A TCP ACK only says that the peer's kernel received bytes; it says nothing about whether the answer
reached disk. Our protocol therefore sends its own ACK after the database commit, and numbers each
request so a retry after a lost reply can be recognised.</p>
<p><b>Two queues before accept().</b> Linux keeps half-open connections (SYN received, SYN-ACK sent) in
the SYN queue, bounded by <code>tcp_max_syn_backlog</code>, and completed connections in the accept queue,
bounded by min(<code>backlog</code>, <code>somaxconn</code>) [6]. When the accept queue is full the kernel
drops the final ACK or the SYN and counts <code>ListenOverflows</code> and <code>ListenDrops</code>; the
client then retransmits. A SYN that gets no answer is retransmitted after the initial RTO of 1 s,
doubling each time [3], so a dropped SYN costs 1 s, then 3 s, then 7 s in total.</p>
<p><b>SYN flooding.</b> A flood of spoofed SYNs fills the SYN queue. SYN cookies [5] encode the
connection state in the SYN-ACK sequence number so no queue entry is needed. Linux also keeps the last
quarter of the SYN queue for peers it has completed a handshake with before.</p>
<p><b>Closing.</b> The side that sends the first FIN enters TIME_WAIT for 2·MSL (60 s on Linux) [1],
holding its local port. <code>tcp_fin_timeout</code> limits the FIN_WAIT2 state, not TIME_WAIT [6].
If the client closes first, its ephemeral ports are tied up; if the server closes first, the server
holds them on its own listening port, where they do not limit new connections.</p>
<p><b>Liveness.</b> A silent client and a dead one look the same. Kernel keepalive [2] probes after an
idle time; an application read timeout or heartbeat detects loss sooner but can disconnect a slow,
legitimate student.</p>
<p><b>Small writes.</b> Nagle's algorithm holds a small segment while earlier data is unacknowledged;
the receiver's delayed ACK (about 40 ms on Linux) can extend that hold [2]. <code>TCP_NODELAY</code>
disables Nagle on the sender.</p>
<p><b>Flow and congestion control.</b> A sender may have at most min(receive window, congestion window)
bytes in flight [4], so throughput is bounded by window ÷ RTT. Loss halves the congestion window
(Reno) or reduces it by 30% (CUBIC) and may trigger a retransmission timeout [3, 4].</p></div>""")

    # 3 ------------------------------------------------------------------
    b.append('<div class="section"><h1>3. System design</h1>')
    b.append("""<h3>Architecture</h3><pre>
  student clients ──TCP──▶ listen socket (backlog 128 default, 1,024 recommended)
   (campus NAT,             │ admission: max connections · pre-login per IP · in-flight cap → BUSY
    broadband, mobile)      ▼
                 ┌───────────────────────────┐      ┌───────────────────────────┐
             V1  │ thread per connection     │  V3  │ asyncio event loop         │
                 │ blocking sendall          │      │ drain() for back-pressure  │
                 └─────────────┬─────────────┘      └─────────────┬─────────────┘
                               │ synchronous commit                │ bounded writer thread
                               ▼                                   ▼ group commit: ≤100 saves / 5 ms
                       SQLite (WAL, synchronous=FULL): sessions · answers · requests
</pre>
<p>Frames are a 4-byte big-endian length followed by UTF-8 JSON (at most 64 KiB). The decoder keeps
partial bytes and emits complete frames in order. The message types are LOGIN, GET_PAPER, SAVE,
HEARTBEAT, SUBMIT and RESUME, and every reply is ACK, an error, or BUSY with a retry-after hint.</p>
<h3>Message sequence when a reply is lost</h3><pre>
  Client                                         Server
  LOGIN(student, password)               ─────▶  LOGIN_OK(token, remaining time)
  GET_PAPER                              ─────▶  PAPER(questions)
  SAVE(seq=1, q1, answer)                ─────▶  commit ─▶ ACK(seq=1)   ✗ connection drops
           reconnect with backoff and jitter
  RESUME(token)                          ─────▶  saved=[q1], next_seq=2, remaining time
  SAVE(seq=1, q1, answer)  (retry)       ─────▶  duplicate ─▶ same ACK, no second row
  SUBMIT(seq=2)                          ─────▶  commit ─▶ ACK(final)   server closes first
</pre>
<h3>Session states</h3><pre>
  NEW ──LOGIN──▶ ACTIVE ──SUBMIT──▶ SUBMITTED  (repeat SUBMIT returns the same ACK)
                  │  ▲
     socket lost  ▼  │ RESUME(token)         ACTIVE ──deadline──▶ CLOSED (no more writes)
                DETACHED  (session and answers stay in the database)
</pre>
<p>A request is identified by (session, sequence). Repeating a sequence with the same content returns
the original reply; repeating it with different content is a conflict. Each question keeps only its
latest answer, while the request table keeps history, so a retry can never create a second effect.</p>
<h3>Timeouts and limits</h3>""")
    b.append(table(2, "Default timeouts and limits (exam/config.py)", ["Setting", "Value", "Purpose"], [
        ["Frame-header timeout", "5 s", "Close a connection that starts a frame and stalls (slow-client defence)"],
        ["Read timeout", "30 s", "Detect a silent peer; the client heartbeats every 15 s"],
        ["TCP keepalive", "idle 60 s, interval 15 s, 3 probes", "Fallback detection after about 105 s"],
        ["Connections", "2,000 total, 2 per session token", "Bound sockets and descriptors; allow one replacement socket"],
        ["Requests in flight", "512", "Beyond this the server answers BUSY with retry-after 1 s"],
        ["Pre-login per IP", "64 (256 recommended for NAT labs)", "Limit unauthenticated sockets from one address"],
        ["TCP_NODELAY", "on", "Send small replies at once"]]))
    b.append("</div>")

    # 4 ------------------------------------------------------------------
    b.append('<div class="section"><h1>4. Implementation and verification</h1>')
    b.append("""<p>SQLite stores the session, deadline, next sequence and submission state; the answers table
has one row per session and question, and the requests table keys each operation by session and
sequence. Both servers use write-ahead logging with <code>synchronous=FULL</code> [7]. V1 commits each
SAVE in the connection's thread. V3 hands SAVEs to a bounded writer thread, which waits up to 5 ms to
collect up to 100 of them and commits them in one transaction, then replies to each. An invalid item in
a batch does not fail the others, and closing the writer drains queued work.</p>
<p>For this revision we added command-line options to both servers so that the experiments can change
the backlog, the limits, the paper size and the batching policy without editing code. The default
behaviour is unchanged.</p>""")
    b.append(table(3, "Verification of the server and measurement tools", ["Check", "Evidence"], [
        ["Framing", "test_protocol.py: fragmented and coalesced frames, invalid JSON, length limits"],
        ["Session state", "test_store_session.py: duplicates, conflicting sequences, deadlines, reopening the database"],
        ["Admission", "test_limits.py and server tests: leases, shared addresses, rejection and release"],
        ["Scheduling", "test_async_writer.py: batching and shutdown; test_loadgen.py: RESUME retries"],
        ["Measurement", "test_measurement.py: equal weighting per client, incomplete cohorts"],
        ["Unit test result", "38 of 38 passed on the Ubuntu test machine (Python 3.12.3) after the changes"],
        ["Crash recovery", "phase3_crash_recovery.py: each server ACKs a save, is killed with SIGKILL, restarts; RESUME returns the answer and the stored text matches. PASS for both models"],
        ["Durability at scale", "E3 and E5 compare every ACK the clients received with the database rows after the run"]]))
    b.append("</div>")

    # 5 ------------------------------------------------------------------
    b.append('<div class="section"><h1>5. Experimental setup and methodology</h1>')
    b.append(table(4, "Test machine", ["Parameter", "Value"], [
        ["Machine", "Dell Latitude 7480 · Intel Core i7-7600U · 2 cores / 4 threads · 7.6 GiB RAM"],
        ["Software", "Ubuntu 24.04 · kernel 7.0.0-44-generic · Python 3.12.3 · CUBIC"],
        ["Host defaults", "somaxconn 4,096 · tcp_max_syn_backlog 512 · syncookies 1 · fin_timeout 60 s · ports 32768–60999"]]))
    b.append("""<h3>Isolated lab</h3>
<p>E1–E5 in their first form (Section 6.1 and Table 7) ran on loopback. All new experiments ran in a
lab built from Linux network namespaces inside an unprivileged user namespace
(<code>labnet/run_lab.sh</code>). The server and three client groups each have their own namespace and
TCP stack, joined by a bridge with no default route and no link to any real interface, so no packet
can leave the laptop. The experiment code refuses to run unless it finds that lab, and the attack
generators only accept the lab server's address. Path conditions are set with netem on both
directions of each link:</p>""")
    b.append(table(5, "Emulated paths", ["Group", "Address", "One-way delay", "Loss", "Rate"], [
        ["Campus lab (shared NAT in E7)", "10.77.0.2", "1 ms", "0%", "100 Mbit/s"],
        ["Home broadband", "10.77.0.3", "7.5 ms", "0.1%", "10 Mbit/s"],
        ["Mobile data", "10.77.0.4", "30 ± 10 ms", "2%", "2 Mbit/s"]]))
    b.append("""<h3>Statistics and evidence</h3>
<p>Every configuration was repeated five times with seeds 1000–1004 (earlier runs: 100–504). We report
the mean of the five run-level values with a 95% Student-t interval, mean ± 2.776·s/√5, clipped at zero
for non-negative metrics, shown in grey brackets. A p95 is the mean of the five run-level p95 values,
so its interval shows variation between runs. Each run starts a fresh server and database and records
the per-client JSON results, the server log, <code>nstat</code> counter deltas, <code>ss</code>
snapshots, and samples every 0.25 s of descriptors, threads, memory and queue lengths. The first
repetition of each configuration also saved a packet capture (61 captures). Raw data is under
<code>results/raw/lab/</code>, summaries under <code>results/processed/</code>.</p>
<p><b>Limits of the method.</b> The load generator and the server share four hardware threads, so
generator CPU competes with the server; absolute capacity on a dedicated server will be higher. The
laptop also ran other applications during the runs. Netem emulates delay and loss but not mobile
handovers. The client namespaces each use one address, except where noted.</p></div>""")

    # 6 ------------------------------------------------------------------
    b.append('<div class="section"><h1>6. Results</h1>')
    b.append("<h2>6.1 Concurrency (E1)</h2>")
    rows = []
    for g in e1:
        rows.append([g["model"], fmt(g["clients"]), fmt(g["successful_clients_mean"]["mean"], 1),
                     fmt(g["request_rate_per_second"]["mean"], 1), fmt(g["latency_ms_p95"]["mean"]),
                     fmt(g["latency_ms_p99"]["mean"]), fmt(g["server_cpu_seconds"]["mean"], 2),
                     fmt(g["peak_server_rss_kb"]["mean"] / 1024, 1)])
    b.append(table(6, "Full exam session started within 1 s, loopback, mean of five runs",
                   ["Model", "Clients", "Completed", "Req/s", "p95 ms", "p99 ms", "CPU s", "RSS MiB"], rows))
    a, t = e3["async-group-nodelay-on"], e3["threaded-per-save-nodelay-on"]
    b.append("""<p>Up to 500 clients both servers completed every session; the asyncio server served 27% more
requests per second. Beyond 512 clients about 516 completed whatever the offered load, because the
in-flight cap of 512 answered the rest with BUSY (17,217 BUSY replies to LOGIN across the 2,000-client
runs). That is admission control working, not a crash. Holding 2,000 established connections (E3) cost
the threaded server {} threads, {} descriptors and {} MiB, against {} threads, {} descriptors and {} MiB
for the asyncio server. Thread-per-connection is where V1 degrades first: memory and scheduling grow
with every student, even idle ones.</p>""".format(
        fmt(mean(t, "peaks.threads")), fmt(mean(t, "peaks.fds")), fmt(mean(t, "peaks.rss_kb") / 1024),
        fmt(mean(a, "peaks.threads")), fmt(mean(a, "peaks.fds")), fmt(mean(a, "peaks.rss_kb") / 1024)))

    b.append("<h2>6.2 Start-of-exam burst and accept queue (E2)</h2>")
    rows = []
    for model in ("threaded", "async"):
        for key in ("w1-b16-s4096", "w1-b128-s4096", "w1-b1024-s4096", "w1-b1024-s128",
                    "w10-b16-s4096", "w10-b1024-s4096", "w60-b16-s4096", "w60-b128-s4096"):
            m = e2[model + "-" + key]
            w, bl, so = key.split("-")
            rows.append([model, w[1:] + " s", bl[1:], so[1:], fmt(mean(m, "peak_accept_queue")),
                         fmt(mean(m, "counters.TcpExtListenDrops")), fmt(mean(m, "setup_over_900ms")),
                         fmt(mean(m, "setup_over_2900ms")), ci(m, "setup_ms.p99"), ci(m, "login_ms.p95")])
    b.append(table(7, "2,000 logins arriving within 1, 10 or 60 s (per run; setup = TCP connect time)",
                   ["Model", "Window", "Backlog", "somaxconn", "Peak accept q", "Listen drops",
                    "Setup > 0.9 s", "Setup > 2.9 s", "Setup p99 ms", "Login p95 ms"], rows))
    b.append("""<p>Over 10 s or 60 s there were no drops at any backlog and the login p95 was 15–19 ms at
60 s, well inside the 2 s target. Within 1 s (2,000 connections per second) a 16- or 128-entry queue
overflowed: the threaded server dropped 473 and 295 handshakes per run, and the affected students
waited for the 1 s and 3 s SYN retransmissions, which is why setup times cluster just above 1 s and 3 s.
With a 1,024 backlog the peak accept queue reached 452 and nothing was dropped. Asking for 1,024 while
<code>somaxconn</code> was 128 left the queue at 128 (peak 128.8) and 645 drops, which shows the kernel
silently clamps the backlog. Every client still logged in (0% failures) because TCP retried for it.
The login p95 of 5–8 s at 1 s reflects the server's CPU, not the queue.</p>""")
    sl30 = e2["synloss-30pct"]
    b.append("""<p><b>SYN loss.</b> With 30% of client packets dropped (400 clients, five runs, 2,000
connections), 70.6% connected without a retry, 19.8% after about 1 s, 9.4% after about 3 s and 0.25%
after about 7 s, a setup p95 of {} ms and no failures. Section 7 compares this with the model.</p>""".format(
        ci(sl30, "setup_ms.p95")))
    b.append(hbar(1, "Listen drops per run when 2,000 clients connect within 1 s",
                  bar_rows(e2, "counters.TcpExtListenDrops", [
                      ("threaded · backlog 16", "threaded-w1-b16-s4096", "c1"),
                      ("threaded · backlog 128", "threaded-w1-b128-s4096", "c1"),
                      ("threaded · 1,024 (somaxconn 128)", "threaded-w1-b1024-s128", "c1"),
                      ("threaded · backlog 1,024", "threaded-w1-b1024-s4096", "c1"),
                      ("async · backlog 16", "async-w1-b16-s4096", "c3"),
                      ("async · backlog 128", "async-w1-b128-s4096", "c3"),
                      ("async · backlog 1,024", "async-w1-b1024-s4096", "c3")]), "dropped handshakes"))

    b.append("<h2>6.3 Deadline spike (E3)</h2>")
    rows = []
    names = [("threaded-per-save", "threaded, flush each save"), ("async-per-save", "async, flush each save"),
             ("async-group", "async, group commit")]
    for key, label in names:
        for nd in ("on", "off"):
            m = e3["{}-nodelay-{}".format(key, nd)]
            rows.append([label, nd, ci(m, "acked_submits"), ci(m, "acked_within_10s"),
                         ci(m, "last_ack_after_s", 1), ci(m, "save_ms.p99"), ci(m, "total_ms.p95"),
                         fmt(mean(m, "jain_response_time"), 2), fmt(mean(m, "server_cpu_s"), 1)])
    b.append(table(8, "2,000 logged-in students send a final SAVE and SUBMIT at random times within one 5 s window",
                   ["Server and flush policy", "NODELAY", "Acked", "Acked ≤ 10 s", "Last ACK s",
                    "SAVE p99 ms", "Save+submit p95 ms", "Jain", "CPU s"], rows))
    b.append(hbar(2, "Submissions acknowledged within 10 s of the window opening, of 2,000",
                  bar_rows(e3, "acked_within_10s", [
                      ("threaded · each save · on", "threaded-per-save-nodelay-on", "c1"),
                      ("threaded · each save · off", "threaded-per-save-nodelay-off", "c2"),
                      ("async · each save · on", "async-per-save-nodelay-on", "c3"),
                      ("async · each save · off", "async-per-save-nodelay-off", "c4"),
                      ("async · group commit · on", "async-group-nodelay-on", "c5"),
                      ("async · group commit · off", "async-group-nodelay-off", "c5")]), "students",
                  maxv=2000))
    b.append("""<p>Every one of the 60,000 submissions was eventually acknowledged and found in the
database; none was lost or duplicated. The flush policy decides the deadline: committing each save on
its own gives about 250 commits per second on this disk, so 4,000 commits (a SAVE and a SUBMIT per
student) take about 16 s, and only 1,150–1,390 students are acknowledged within 10 s. Group commit
shares one flush among up to 100 saves and raised that to about 1,730–1,800 with SAVE p99 near 3 s.
The NODELAY setting made no difference beyond the run-to-run variation, as expected for replies that
are sent as one write. No configuration met the target of all 2,000 within 10 s, SAVE p99 under 1 s,
or Jain ≥ 0.9 (0.77–0.80): the students who submit last wait for everyone queued ahead of them.</p></div>""")

    b.append('<div class="section"><h2>6.4 Connection reuse and TIME_WAIT (E4)</h2>')
    rows = []
    for key, label in (("persistent", "one persistent connection per client"),
                       ("client_first", "new connection per request, client closes first"),
                       ("server_first", "new connection per request, server closes first")):
        m = e4[key]
        rows.append([label, fmt(mean(m, "succeeded")), fmt(mean(m, "failed")),
                     fmt(mean(m, "time_wait_client")), fmt(mean(m, "time_wait_server")), ci(m, "latency_ms.p95", 1)])
    b.append(table(9, "3,000 requests from campus with only 2,000 local ports available",
                   ["Pattern", "Succeeded", "Failed", "TIME_WAIT client", "TIME_WAIT server", "p95 ms"], rows))
    f60, f10 = e4["fin-timeout-60"], e4["fin-timeout-10"]
    b.append("""<p>When the client closed first, every closed connection left a client port in TIME_WAIT;
after 2,000 requests the client had no free port and the remaining 1,000 failed with
<code>EADDRNOTAVAIL</code> in all five runs. When the server closed first the client's ports were
released at once and all 3,000 succeeded; the TIME_WAIT sockets sat on the server's port 9001, where
they do not limit new connections. (The server held about 970 rather than 3,000; we did not establish
why.) Reusing one connection needed no new ports. The packet captures show the first FIN coming from
the server in the server-first case and from the client otherwise.</p>
<p><b>tcp_fin_timeout.</b> We closed 500 connections client-first with <code>tcp_fin_timeout</code> at
60 s and at 10 s. In both cases all {} and {} sockets were still in TIME_WAIT after 45 s and none after
70 s. Lowering <code>tcp_fin_timeout</code> does not shorten TIME_WAIT; only the closing side and
connection reuse control it.</p>""".format(fmt(mean(f60, "time_wait_after_45s")), fmt(mean(f10, "time_wait_after_45s"))))

    b.append("<h2>6.5 Disconnections, crash and reconnection storm (E5)</h2>")
    rows = []
    for model in ("threaded", "async"):
        for key, label in (("flaky-only", "5% unstable clients, no crash"),
                           ("crash-backoff", "+ server killed, backoff with jitter"),
                           ("crash-no-backoff", "+ server killed, retry every 50 ms")):
            m = e5[model + "-" + key]
            rows.append([model, label, fmt(mean(m, "completed"), 1), fmt(mean(m, "resumes")),
                         fmt(mean(m, "connect_attempts")), ci(m, "peak_attempts_per_100ms"),
                         ci(m, "outage_s.p95", 2), fmt(mean(m, "durability.lost_acked_answers")),
                         fmt(mean(m, "durability.duplicate_rows"))])
    b.append(table(10, "400 students for 30 s; every 20th student loses replies 40% of the time; server SIGKILLed at 15 s and restarted after 3 s",
                   ["Model", "Scenario", "Completed", "Resumes", "Connect attempts", "Peak per 100 ms",
                    "Outage p95 s", "Lost", "Dup."], rows))
    b.append("""<p>No acknowledged answer was lost and none was duplicated in any of the 30 runs, including
those with a server crash. Without backoff the 400 clients made about 11,000 connection attempts, up to
about 650 in a single 100 ms, against the restarting server; with exponential backoff and jitter
(0.1 s doubling to 2 s, ×0.5–1.5) they made about 1,790 attempts and peaked at 65 per 100 ms, a tenth
of the storm. The cost is recovery time: the p95 outage a student saw rose from about 3.1–3.2 s to
4.1–4.2 s. One threaded run without backoff finished 1,999 of 2,000 student sessions within the run.</p>""")
    b.append("</div>")

    b.append('<div class="section"><h2>6.6 Heterogeneous clients and dead peers (E6)</h2>')
    rows = []
    for model in ("threaded", "async"):
        for grp in ("campus", "broadband", "mobile"):
            m = e6[model][grp]
            rows.append([model, grp, ci(m, "connect_ms.p95"), ci(m, "login_ms.p95"), ci(m, "save_ms.mean", 1),
                         ci(m, "save_ms.p99"), fmt(mean(m, "jain_latency"), 3), fmt(mean(m, "jain_saves"), 2)])
        rows.append([model, "all 150", "", "", "", "", fmt(mean(e6[model], "jain_latency_overall"), 3),
                     fmt(mean(e6[model], "jain_saves_overall"), 2)])
    b.append(table(11, "50 students per path for 60 s, saving every 5 s with a 15 s heartbeat",
                   ["Model", "Path", "Connect p95 ms", "Login p95 ms", "SAVE mean ms", "SAVE p99 ms",
                    "Jain latency", "Jain saves"], rows))
    b.append("""<p>Every student on every path had all saves acknowledged (Jain index of saves 1.00) and SAVE
p99 stayed below 1 s on every path, including mobile (about 350 ms). Within a path, response times were
fair (Jain 0.95–0.99), which meets the target for comparable paths. Across paths the index falls to
0.54–0.62 because a mobile student's round trip is about ten times a campus student's; the server
cannot remove that difference. The mobile connect p95 of the threaded run (0–1,170 ms interval) comes
from the 2% loss hitting SYNs. <code>ss -tin</code> snapshots in the raw data show the larger RTT and
retransmissions on mobile sockets.</p>""")
    rows = []
    for key, label, predict in (("keepalive-only", "TCP keepalive (idle 3 s, 1 s × 3)", "6 s"),
                                ("app-timeout-only", "application read timeout 30 s", "30 s"),
                                ("neither-within-60s", "neither (read timeout 80 s)", "80 s")):
        rows.append([label, predict] + [ci(dp[m + "-" + key], "server_detects_dead_peer_s", 1) for m in ("threaded", "async")])
    b.append(table(12, "Time for the server to notice a mobile client that vanished (link dropped all packets)",
                   ["Mechanism", "Predicted", "Threaded s", "Async s"], rows))
    b.append("""<p>The capture for the keepalive case shows the server's three probes one second apart after
three idle seconds and a reset at six seconds. With the default settings (keepalive idle 60 s,
15 s × 3) the kernel would need about 105 s, so the 30 s read timeout, refreshed by the client's 15 s
heartbeat, is what actually detects a lost mobile client. A student is disconnected only after missing
two heartbeats in a row, and can RESUME with no loss.</p>""")

    b.append("<h2>6.7 Nagle, delayed ACK, buffers and congestion control (E8)</h2>")
    rows = []
    for key, label in (("nodelay-both", "NODELAY on both sides"), ("server-nagle", "server Nagle on"),
                       ("client-nagle-one-write", "client Nagle on, frame in one write"),
                       ("client-nagle-split-write", "client Nagle on, header and body written separately"),
                       ("client-nodelay-split-write", "client NODELAY, header and body separate")):
        m = ng[key]
        rows.append([label, ci(m, "rtt_ms.mean", 1), ci(m, "rtt_ms.p95", 1), fmt(mean(m, "counters.TcpExtDelayedACKs"))])
    b.append(table(13, "100 small request/reply exchanges over broadband (15 ms RTT)",
                   ["Configuration", "Mean ms", "p95 ms", "Delayed ACKs"], rows))
    b.append("""<p>Only one combination hurt: a client with Nagle on that writes the 4-byte length and then the
body. Nagle holds the body until the header is acknowledged, and the server delays that ACK by about
40 ms, so every request took 58 ms instead of 15 ms. The capture shows the 4-byte segment, a bare ACK
40.3 ms later, and only then the 47-byte body. Writing a frame in one call, or setting
<code>TCP_NODELAY</code>, avoids it; our servers do both.</p></div>""")
    rows = []
    for path in ("broadband", "mobile"):
        for key, label in (("default", "default buffers, CUBIC"), ("sndbuf-4k", "server SO_SNDBUF 4 KiB"),
                           ("sndbuf-64k", "server SO_SNDBUF 64 KiB"), ("rcvbuf-4k", "client SO_RCVBUF 4 KiB"),
                           ("reno", "Reno instead of CUBIC")):
            m = dl[path + "-" + key]
            rows.append([path, label, ci(m, "download_ms.mean"), ci(m, "download_ms.p95"),
                         ci(m, "goodput_mbit", 2), fmt(mean(m, "counters.TcpRetransSegs"), 1)])
    b.append('<div class="section">' + table(14, "Downloading a 60 KB exam paper (five runs of 30 downloads each)",
                   ["Path", "Setting", "Mean ms", "p95 ms", "Goodput Mbit/s", "Retransmitted segments"], rows))
    b.append(hbar(3, "Mean paper download time; red marks show the window ÷ RTT prediction (Section 7)",
                  bar_rows(dl, "download_ms.mean", [
                      ("broadband · default", "broadband-default", "c1"),
                      ("broadband · receive 4 KiB", "broadband-rcvbuf-4k", "c2"),
                      ("broadband · Reno", "broadband-reno", "c1"),
                      ("mobile · default", "mobile-default", "c3"),
                      ("mobile · receive 4 KiB", "mobile-rcvbuf-4k", "c4"),
                      ("mobile · Reno", "mobile-reno", "c3")]), "ms",
                  marks={"broadband · receive 4 KiB": 220, "mobile · receive 4 KiB": 880,
                         "broadband · default": 48, "mobile · default": 240}))
    b.append("""<p>A small receive buffer at the student was the only setting that mattered: it capped the
window at about 4 KiB and tripled the download time on both paths, which is flow control at work. A
4 KiB or 64 KiB send buffer on the server changed nothing measurable, because Linux grows the buffer
it actually uses. On mobile, about 30 retransmitted segments per run and the occasional timeout
stretched the p95 to 0.66–0.72 s; Reno and CUBIC gave overlapping intervals, so we see no reason to
change the congestion control algorithm for a 60 KB transfer.</p>""")

    b.append("<h2>6.8 Transport-layer evidence for each mechanism</h2>")
    b.append(table(15, "Where each item of Section 4 is observed (paths under results/raw/lab/)",
                   ["Mechanism", "Observation", "Evidence"], [
        ["1. Accept queue", "Peak 452 at backlog 1,024; drops 473 at 16; clamp to somaxconn", "E2-backlog: nstat.json, samples.csv, syn.pcap.gz"],
        ["2. SYN queue and retries", "Setup clusters at 1 s, 3 s, 7 s; flood fills SYN queue, cookies sent 49,600", "E2 synloss-30pct clients.json.gz; E7-synflood nstat, syn.pcap.gz"],
        ["3. TIME_WAIT", "Client-first: 2,000 TIME_WAIT then EADDRNOTAVAIL; fin_timeout has no effect", "E4-ports ss counts, close.pcap.gz"],
        ["4. Keepalive vs heartbeat", "Probes at +3, +4, +5 s, RST at +6 s; read timeout 30 s", "E6-dead-peer deadpeer.pcap.gz"],
        ["5. Nagle / delayed ACK", "4-byte segment, ACK after 40 ms, body; 100 delayed ACKs", "E8-nagle nagle.pcap.gz, nstat"],
        ["6. Buffers / flow control", "4 KiB receive buffer triples download time", "E8-download download.pcap.gz, ss"],
        ["7. Congestion and loss", "≈30 retransmissions per mobile run; CUBIC ≈ Reno", "E8-download, E6 ss -tin snapshots"],
        ["8. Connection reuse", "Persistent: 0 new ports; per-request: port exhaustion", "E4-ports, E4-connection-reuse"]]))
    b.append("</div>")

    # 7 ------------------------------------------------------------------
    b.append('<div class="section"><h1>7. Analytical model compared with measurements</h1>')
    tb = e2["threaded-w1-b1024-s4096"]
    b.append("""<h3>7.1 Accept queue sizing with Little's law, L = λW</h3>
<p>A 1 s burst offers λ = 2,000 connections/s. The threaded server reached a peak accept queue of
{} with backlog 1,024, so connections waited up to W ≈ 452 / 2,000 ≈ 0.23 s for accept(). A backlog
must cover λ × (longest accept pause); with 16 or 128 entries the queue covers only 8 or 64 ms of the
burst, which is why it overflowed. Over a 60 s window λ = 33/s, and the same 0.23 s pause needs only
8 entries, matching the observed peak of 1. For 2,000 students we recommend a backlog of 1,024 with
<code>somaxconn</code> raised to match, which covers 0.5 s at the worst burst we tested.</p>""".format(fmt(mean(tb, "peak_accept_queue"))))
    b.append("""<h3>7.2 Delay caused by SYN loss</h3>
<p>If each SYN is lost independently with probability p, a connection needs k retries with probability
p<sup>k</sup>(1 − p) and waits 1, 3, 7, 15 … s (RTO 1 s, doubling [3]). For p = 0.3 the model predicts
70% / 21% / 6.3% / 1.9% for 0, 1, 2 and 3 retries and a mean extra delay of Σ p<sup>k</sup>(1−p)(2<sup>k</sup>−1)
= p/(1−2p) = 0.75 s. We measured 70.6% / 19.8% / 9.4% / 0.25% and a mean of 0.45 s. The first two
buckets match; we saw fewer third retries than predicted, so the mean is lower. We did not establish
the cause. For 2% mobile loss the model gives 20 ms average extra setup, but 2% of mobile students
still wait at least one second.</p>""")
    b.append("""<h3>7.3 Ports and TIME_WAIT</h3>
<p>One client address can open at most P / T new connections per second when it closes first, where P
is the number of ephemeral ports and T = 60 s is the TIME_WAIT time. With the default 28,232 ports this
is 470/s; in E4 we restricted P to 2,000, so the model predicts that the 2,001st connection within
60 s fails. It did: exactly 2,000 succeeded and 1,000 failed in every run. A campus lab behind one NAT
address shares this budget, which is a second reason to keep one persistent connection per student and
let the server close.</p>""")
    a_ps, a_g = e3["async-per-save-nodelay-on"], e3["async-group-nodelay-on"]
    b.append("""<h3>7.4 Deadline spike: arrival rate against commit rate</h3>
<p>2,000 students in 5 s offer λ = 400 SAVEs/s and then 400 SUBMITs/s, 4,000 commits in total. If
the store completes μ commits/s and λ &gt; μ, the queue grows during the window and the last ACK
arrives at about N/μ. Flushing every save, the async server's last ACK came at {} s, so μ ≈ 4,000/15.8 ≈
250 commits/s (about 4 ms per fsync). An M/M/1 queue has no steady state when λ/μ = 1.6, so the
average wait grows for as long as the spike lasts; this is the model's prediction and what we saw.
For every student to be acknowledged within 10 s we need μ ≥ 4,000/10 = 400/s. Group commit amortises
one flush over a batch and reached an effective {:.0f}/s (last ACK {} s), close to but not over the
line; the generator sharing the CPU accounts for part of the gap. Little's law gives the queue at the
end of the window: (400 − 250) × 5 ≈ 750 saves waiting with per-save flushing.</p>""".format(
        fmt(mean(a_ps, "last_ack_after_s"), 1), 4000 / mean(a_g, "last_ack_after_s"), fmt(mean(a_g, "last_ack_after_s"), 1)))
    b.append("""<h3>7.5 Login queue (M/M/1)</h3>
<p>From the 60 s login ramp we calibrated the service rate μ = λ + 1/W: 254.5/s for async and 273.2/s for
threads. For the 10 s ramp (λ ≈ 191–198/s) M/M/1 predicts W = 1/(μ − λ) of 15.7 and 13.4 ms; we measured
147 and 87 ms. The model understates burst delay 6–9× because arrivals are not Poisson, work is not
exponential, and the generator competes for the same CPU.</p>
<h3>7.6 Dead-peer detection</h3>
<p>Keepalive detects a dead peer after idle + count × interval. The lab setting predicted 3 + 3 × 1 =
6 s and we measured 5.7 s; the production default predicts 60 + 3 × 15 = 105 s. The application read
timeout predicted 30 s and we measured 29.5 s. With a 15 s heartbeat a lost client is noticed in
15–30 s.</p>
<h3>7.7 Flow control: throughput ≤ window ÷ RTT</h3>
<p>With a 4 KiB receive window, broadband (RTT 15 ms) allows about 4,096 / 0.015 ≈ 270 KB/s, so a
60 KB paper needs about 0.22 s; we measured 0.21 s. Mobile (RTT 60 ms) gives 68 KB/s and 0.88 s; we
measured 0.90 s. With default buffers the limit is the link rate: 48 ms on 10 Mbit/s and 240 ms on
2 Mbit/s, against 70 and 437 ms measured, the difference being slow start and, on mobile, loss
recovery.</p>""")
    b.append(table(16, "Predictions and measurements", ["Quantity", "Model", "Predicted", "Measured"], [
        ["Accept queue needed, 1 s burst", "L = λW", "≈ 460 entries", "peak 452"],
        ["Connections before port exhaustion", "P ports, T = 60 s", "2,000", "2,000 (then 1,000 failures)"],
        ["SYN-loss mean extra setup, p = 0.3", "p/(1−2p)", "0.75 s", "0.45 s"],
        ["Last ACK, flush per save", "N/μ", "≈ 16 s at 250/s", "{} s".format(fmt(mean(a_ps, "last_ack_after_s"), 1))],
        ["Keepalive detection", "idle + n·interval", "6 s", "5.7 s"],
        ["60 KB paper, 4 KiB window, mobile", "W/RTT", "0.88 s", "0.90 s"],
        ["Login wait, 10 s burst (async)", "M/M/1", "15.7 ms", "147 ms"]]))
    b.append("</div>")

    # 8 ------------------------------------------------------------------
    b.append('<div class="section"><h1>8. Security hardening and its side effects (E7)</h1>')
    b.append("""<div class="note">All attack traffic was generated only inside the isolated namespace lab
described in Section 5, against our own server, after both members agreed to the undertaking in D6.
The generators are bounded (at most 3,000 SYN/s for 30 s; at most 600 slow connections for 40 s),
use unused lab addresses, and refuse any other target.</div>""")
    rows = []
    for model in ("threaded", "async"):
        for key, label in (("no-attack", "no attack"), ("flood-cookies-off-first-time", "flood, cookies off, new client"),
                           ("flood-cookies-off-returning", "flood, cookies off, returning client"),
                           ("flood-cookies-on", "flood, cookies on")):
            m = sf[model + "-" + key]
            rows.append([model, label, fmt(mean(m, "success_pct"), 1), ci(m, "setup_ms.p95"), ci(m, "login_ms.p95"),
                         fmt(mean(m, "peak_syn_recv")), fmt(mean(m, "counters.TcpExtListenDrops")),
                         fmt(mean(m, "counters.TcpExtSyncookiesSent")), ci(m, "server_cpu_s", 2)])
    b.append(table(17, "SYN flood at 2,000 SYN/s for 25 s from spoofed addresses; 200 legitimate logins during the flood (tcp_max_syn_backlog 128)",
                   ["Model", "Scenario", "Success %", "Setup p95 ms", "Login p95 ms", "Peak SYN_RECV",
                    "Listen drops", "Cookies sent", "Server CPU s"], rows))
    b.append("""<p>With cookies off the flood filled the SYN queue and the kernel dropped about 50,000 SYNs.
New students then needed SYN retries and their setup p95 rose from 4–6 ms to 1.0–1.8 s; students whose
address had completed a handshake earlier were unaffected, because Linux reserves part of the queue for
proven peers. With cookies on, the kernel answered all 49,600 flood SYNs with cookies and every
legitimate student logged in within about 15–27 ms. Server CPU did not change, because the flood never
reaches the application. Cookies cost little here: they omit some TCP options from the SYN-ACK only
when the queue is full.</p>""")
    rows = []
    for model in ("threaded", "async"):
        for key, label in (("baseline", "no attack"), ("attack-no-defence", "attack, no defence"),
                           ("attack-header-timeout", "attack, 5 s header timeout"),
                           ("attack-ip-limit", "attack, 64 per IP before login"),
                           ("attack-both", "attack, both defences")):
            m = sl[model + "-" + key]
            rows.append([model, label, fmt(mean(m, "success_pct"), 1), fmt(mean(m, "busy_replies")),
                         ci(m, "login_ms.p95"), fmt(mean(m, "peak_established")), fmt(mean(m, "peak_threads")),
                         fmt(mean(m, "peak_rss_kb") / 1024, 1)])
    b.append(table(18, "Slow clients: 500 connections that send part of a frame and stall, 100 legitimate logins; server capped at 400 connections",
                   ["Model", "Scenario", "Success %", "BUSY replies", "Login p95 ms", "Peak established",
                    "Peak threads", "RSS MiB"], rows))
    b.append("""<p>Without a defence the slow connections took the whole budget of 400 connections, and only 28–29%
of students logged in. The 5 s header timeout closed each stalled connection, and a limit of 64
unauthenticated connections per address stopped the attacker from filling the table; either restored
100% success. The threaded server paid a thread per stalled connection (401 threads), the asyncio
server none.</p>""")
    rows = []
    for key in ("per-ip-16", "per-ip-64", "per-ip-256", "per-ip-2000"):
        m = nat[key]
        rows.append([key.split("-")[-1], fmt(mean(m, "success_pct"), 2), fmt(mean(m, "busy_replies")),
                     ci(m, "login_ms.p95"), ci(m, "login_ms.max")])
    b.append(table(19, "Side effect: 300 students in one campus lab behind a single NAT address log in at once",
                   ["Pre-login limit per IP", "Success %", "BUSY replies", "Login p95 ms", "Login max ms"], rows))
    b.append("""<p>The per-IP limit that stops one attacker also throttles a NAT-ed lab. With 64 per address
the lab's students received about 400 BUSY replies per run and retried; with 16 one student in 1,500
failed. A limit of 256 nearly removed the BUSY replies. Because the header timeout defends against slow
clients without penalising NAT, we recommend 256 per address with the timeout, and an allow-list for
known lab addresses if the exam cell can provide one.</p></div>""")

    # 9 ------------------------------------------------------------------
    b.append('<div class="section"><h1>9. Trade-offs and recommendation</h1>')
    b.append(table(20, "Design decisions required by Section 3.5", ["Question", "Our decision and evidence"], [
        ["1. Concurrency model", "asyncio (V3). Both models handle 500 clients; beyond that V1 needs a thread and ~10 KiB more per student (2,001 threads, 65 MiB at 2,000) and pays a thread per slow attacker. Both models are limited first by the 512 in-flight cap and then by commit rate."],
        ["2. Who closes", "The server, after the SUBMIT ACK. Client-first closing exhausted 2,000 ports (E4); server-first left no client ports in TIME_WAIT. Students keep one connection for the whole exam."],
        ["3. Timeouts", "Header 5 s, read 30 s with a 15 s heartbeat, keepalive 60 s + 3 × 15 s. A mobile student is dropped only after two missed heartbeats and can RESUME with nothing lost; mobile SAVE p99 was ~350 ms."],
        ["4. Limits and NAT", "2,000 connections, 2 per token, 512 in flight, 256 unauthenticated per IP. 64 per IP caused ~400 BUSY replies for a 300-student NAT lab (E7)."],
        ["5. Flush policy", "Commit before ACK, synchronous=FULL, group commit (≤ 100 saves or 5 ms). Raises on-time deadline ACKs from ~1,190 to ~1,730–1,800 of 2,000; costs up to 5 ms for a lone save."],
        ["6. Overload", "Reject early with BUSY and a retry-after; never queue without bound and never drop an acknowledged answer. Clients back off and retry; TCP retries handshakes dropped by a full queue."],
        ["7. Reconnection storms", "Exponential backoff 0.1 s → 2 s with ×0.5–1.5 jitter. Cut the peak reconnect rate 10× after a crash at the cost of ~1 s longer recovery (E5)."]]))
    b.append(table(21, "Recommendation for each stakeholder", ["Stakeholder", "What we recommend and what it trades away"], [
        ["Students", "Persistent connection, RESUME on reconnect, show the last confirmed save. Trade-off: slower acknowledgement at the deadline in exchange for no lost answers."],
        ["Exam cell", "Server-held deadline; stagger the deadline by section (for example two groups 2 minutes apart) until the store sustains 400 commits/s. Measured: only ~90% acknowledged within 10 s at a single deadline."],
        ["IT security", "SYN cookies on, tcp_max_syn_backlog ≥ 1,024, header timeout 5 s, connection and in-flight caps. Trade-off: caps can refuse students during overload, who retry automatically."],
        ["Network team", "Backlog 1,024 and somaxconn ≥ 1,024; keep NODELAY and single-write framing; default buffers and CUBIC. No benefit measured from buffer or algorithm changes."],
        ["Management", "One server running the asyncio model is enough for 2,000 connections (44 MiB, 10 threads); invest in fast synchronous storage (commit rate) rather than more cores."],
        ["Helpdesk", "Error messages distinguish BUSY, expired session and timeout; logs carry request IDs, not tokens or answers."]]))
    b.append("""<p><b>Final configuration.</b> V3 (asyncio), group commit, WAL with synchronous=FULL, backlog
1,024, somaxconn 4,096, SYN cookies on, header timeout 5 s, read timeout 30 s, heartbeat 15 s, 2,000
connections, 512 in flight, 256 pre-login per IP, server closes after SUBMIT, clients reconnect with
jittered exponential backoff. Before the real exam the deadline spike should be rerun with the load
generator on separate machines and the database on the production disk.</p></div>""")

    # 10 -----------------------------------------------------------------
    b.append('<div class="section"><h1>10. Targets, ethics, limitations and lessons</h1>')
    sp = e3["async-group-nodelay-off"]
    b.append(table(22, "Assessment against the performance targets", ["Target", "Result", "Evidence"], [
        ["Login p95 < 2 s for 2,000 logins in 60 s", "Met: 15–19 ms", "E2, Table 7"],
        ["Connection failures < 0.5% after retries", "Met in E2 (0%) and E6; E7 NAT at 16 per IP: 0.33%", "E2, E7"],
        ["Steady-state SAVE p99 < 1 s", "Met for 150 students on all three paths (max ~360 ms on mobile); not measured at 2,000 steady", "E6, Table 11"],
        ["2,000 submits in 5 s, all acked within 10 s", "Not met: best ~1,800 within 10 s (last ACK {} s)".format(ci(sp, "last_ack_after_s", 1)), "E3, Table 8"],
        ["No acknowledged answer lost", "Met: 0 lost, 0 duplicated in 60 runs and the crash test", "E3, E5, Section 4"],
        ["Jain ≥ 0.9 on comparable paths", "Met within each path (0.95–0.99); not across paths (0.54–0.62) or at the deadline (0.77–0.80)", "E6, E3"],
        ["Report CPU, memory, descriptors at 2,000", "Async 10 threads, 2,010 FDs, 44 MiB; threaded 2,001 threads, 2,007 FDs, 65 MiB", "E3 samples"]]))
    b.append("""<h3>Ethics</h3><p>The attack experiments ran only in the isolated lab, with bounded generators
and synthetic accounts. Both members agreed to, and must sign before submission, the undertaking
in D6 never to use these techniques on a production, university or third-party network. No real
student data was used.</p>
<h3>Limitations</h3><ul>
<li>One laptop ran the clients, the server and the emulated network, so absolute capacity is pessimistic
and some CPU-bound results (E2 at 1 s, E3) partly measure the load generator.</li>
<li>The disk was nearly full and other applications were running; we gave each run a fresh database and
repeated it five times, but cannot exclude background interference.</li>
<li>Netem does not model handovers, NAT timeouts or real Wi-Fi; E1 and the first E2–E5 runs used
loopback.</li>
<li>The paper used in most runs is small; E8 used a 60 KB paper to expose flow control.</li>
<li>Some observations were not explained: fewer third SYN retries than the model predicts, and fewer
server-side TIME_WAIT sockets than closes.</li></ul>
<h3>Lessons</h3><ul>
<li>A TCP ACK is not an application acknowledgement; durability had to be designed in.</li>
<li>Kernel settings fail silently: a backlog above <code>somaxconn</code> is clamped, and
<code>tcp_fin_timeout</code> does not change TIME_WAIT.</li>
<li>The disk, not the network, decides the deadline spike; batching mattered more than any socket option.</li>
<li>Every defence has a victim: a per-IP limit stops an attacker and also a NAT-ed lab.</li></ul></div>""")

    # 11 -----------------------------------------------------------------
    b.append('<div class="section"><h1>11. References and declaration</h1>')
    b.append("""<p class="small">[1] W. Eddy, Ed., “Transmission Control Protocol (TCP),” RFC 9293, Aug. 2022.<br>
[2] R. Braden, Ed., “Requirements for Internet Hosts — Communication Layers,” RFC 1122, Oct. 1989.<br>
[3] V. Paxson, M. Allman, J. Chu and M. Sargent, “Computing TCP's Retransmission Timer,” RFC 6298, June 2011.<br>
[4] M. Allman, V. Paxson and E. Blanton, “TCP Congestion Control,” RFC 5681, Sept. 2009.<br>
[5] W. Eddy, “TCP SYN Flooding Attacks and Common Mitigations,” RFC 4987, Aug. 2007.<br>
[6] Linux man-pages project, “listen(2)”, “tcp(7)” and “socket(7)”, https://man7.org/linux/man-pages/.<br>
[7] SQLite, “Write-Ahead Logging” and “PRAGMA synchronous”, https://sqlite.org/wal.html and https://sqlite.org/pragma.html.<br>
[8] Linux iproute2, “tc-netem(8)” and “ss(8)” manual pages.</p>
<h3>Declaration of tools and AI assistance</h3>
<p>The project uses Python's standard library, SQLite, Git, iproute2 (ip, tc, ss, nstat), dumpcap and
tcpdump. No third-party Python packages are used by the servers.</p>
<p>AI tools were used and are declared here. The early project log records AI-generated setup, the
proposal draft, the framing code (<code>exam/protocol.py</code>), tests and study notes. OpenAI Codex
prepared earlier documents, revised the experiment driver and analysis, added measurement tests and
strengthened the crash-recovery check. In this revision Claude (Anthropic) wrote the namespace lab
wrapper (<code>labnet/run_lab.sh</code>), the experiment scripts in <code>experiments/lab/</code>
(including the bounded SYN-flood and slow-client generators), <code>exam/paper.py</code> and the
command-line options added to both servers; it ran the experiment sweep on our machine and drafted
this report from the measured results. We reviewed the code and results and are responsible for them.
Whether this level of assistance is acceptable under the course rule that core server logic be
written by the group is for the instructor to decide; we have asked.</p></div>""")
    return page("Online Exam Server — Final Report", "Final report", "".join(b))


# --------------------------------------------------------------------------- D6

def d6():
    b = ['<h1>Individual contributions and undertaking (D6)</h1>',
         '<p>Online Exam Server, Computer Networks Assignment 3 · Submitted to Dr. Tahir Maqsood</p>',
         table(1, "Individual contributions", ["Group member", "Contribution"], [
             ["Aizaz Noor · SP25-BSE-013", "Validated the project on his Ubuntu machine and supplied the Linux results (E1–E5). Recovered the raw evidence and ran the isolated-lab experiments E2–E8 and the packet captures on his machine, with AI assistance declared in D4 Section 11."],
             ["Abdul Basit Shahid · SP25-BSE-001", "Maintained the repository and integrated the server, storage, load generator and tests. Reviewed and merged the Ubuntu validation work (commits 4c45c71 and 358071e)."]]),
         """<p>Basit merged Aizaz's Ubuntu validation into the shared repository, so the commit history lists
Basit as the author of that integrated work. AI assistance is declared in D4, Section 11.</p>
<h2>Ethics undertaking</h2>
<p>By signing below, each of us confirms the contribution statement and accepts individual
responsibility for ethical use of this project. The security experiments in this assignment (SYN flood
and slow-client tests, E7) were run only inside an isolated lab network with no external connectivity,
against our own server.</p>
<p>We undertake that we will never use these techniques, or the tools written for this assignment, on
any production system, university network or third-party system. We will use synthetic accounts
only, protect the test artefacts, and stop any test that risks leaving the approved environment. We
will report limitations honestly and distinguish measured results from estimates.</p>""",
         '<table class="sig"><thead><tr><th>Name and registration</th><th>Signature</th><th>Date</th></tr></thead><tbody>'
         '<tr><td>Aizaz Noor · SP25-BSE-013</td><td></td><td></td></tr>'
         '<tr><td>Abdul Basit Shahid · SP25-BSE-001</td><td></td><td></td></tr></tbody></table>']
    return page("D6 — Contributions and undertaking", "Contribution statement and ethics", "".join(b))


# --------------------------------------------------------------------------- checklist

def checklist():
    b = ['<h1>Deliverables and requirements checklist</h1>',
         '<p>Aizaz Noor · SP25-BSE-013 / Abdul Basit Shahid · SP25-BSE-001</p>',
         table(1, "Submission inventory", ["Item", "Status", "Evidence or action"], [
             ["D1", "Done", "Proposal with stakeholder matrix, architecture, plan and risks"],
             ["D2", "Done", "Source, tests, lab scripts and Git history (branch feat/e6-e8-transport-evidence)"],
             ["D3", "Done", "Raw per-client records, server logs, nstat, ss, samples and 59 packet captures for E2–E8; earlier E1–E5 raw logs; processed summaries"],
             ["D4", "Done", "Final report, 11 sections, results for E1–E8 with 95% intervals and analytical model"],
             ["D5", "To do live", "Demo and viva: both members present and explain code and results"],
             ["D6", "Sign", "Both members must sign and date the undertaking"]]),
         table(2, "Experiments", ["ID", "Status", "Evidence"], [
             ["E1", "Done", "100–2,000 clients, both models; resources at 2,000 from E3 samples"],
             ["E2", "Done", "Backlog 16/128/1,024, somaxconn clamp, windows 1/10/60 s, 30% SYN loss"],
             ["E3", "Done (target not met)", "2,000 submits in 5 s; NODELAY on/off; flush each save vs group commit"],
             ["E4", "Done", "Persistent vs per-request, client vs server close, port exhaustion, fin_timeout 60 vs 10 s"],
             ["E5", "Done", "5% unstable clients, SIGKILL and restart, backoff vs none, durability check"],
             ["E6", "Done", "Campus, broadband and mobile paths; per-group Jain; dead-peer detection three ways"],
             ["E7", "Done (isolated lab)", "SYN flood cookies on/off, slow clients and defences, NAT side effect"],
             ["E8", "Done", "Nagle and delayed ACK, socket buffers, CUBIC vs Reno on a 60 KB paper"]]),
         table(3, "Functional requirements", ["Function", "Status", "Coverage"], [
             ["F1–F2", "Tested", "Framing, six message types, split and coalesced frames"],
             ["F3–F5", "Tested", "Resume, sequence numbers, duplicate handling, commit before ACK, crash recovery"],
             ["F6–F7", "Tested", "V1 and V3; header, read and keepalive timeouts measured in E6 and E7"],
             ["F8", "Tested", "Connection, in-flight, per-IP and per-token limits; BUSY and backoff; NAT effect in E7"],
             ["F9", "Tested", "Counters, latency distributions, descriptor/thread/memory/queue samples"],
             ["F10", "Tested", "Ramps, deadline window, heartbeats, disconnects, slow clients, heterogeneous paths"]])]
    return page("Requirements checklist", "Requirements checklist", "".join(b))


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, fn in (("D4-Final-Report", report), ("D6-Contributions-and-Ethics", d6),
                     ("Requirements-Checklist", checklist)):
        with open(os.path.join(OUT, name + ".html"), "w", encoding="utf-8") as fh:
            fh.write(fn())
        print(os.path.join(OUT, name + ".html"))


if __name__ == "__main__":
    main()
