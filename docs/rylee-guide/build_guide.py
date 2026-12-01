"""Builds docs/rylee-guide/Rylee_Study_Tutor_Guide.html (pictures embedded, works offline).

Run:  python docs/rylee-guide/build_guide.py
Pictures live in docs/rylee-guide/img/.  To swap the drawn Desktop-icon picture for a
real screenshot, save it as img/step_icon.jpg (any width) and run this script again.
The optional video sits next to the HTML as Rylee_Study_Tutor_how_to.mp4.
"""
import base64
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMG = HERE / "img"


def b64(name: str) -> str:
    return "data:image/jpeg;base64," + base64.b64encode((IMG / name).read_bytes()).decode()


HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rylee's Study Tutor - Quick Guide</title>
<style>
  :root{--bg:#f4f7fc;--card:#fff;--ink:#14213d;--muted:#5b6b86;--blue:#2f6fed;--red:#e53935;--line:#dde5f2;--ok:#1e8e4e}
  @media (prefers-color-scheme: dark){
    :root{--bg:#10141c;--card:#181e2a;--ink:#e8eefc;--muted:#9fb0cf;--blue:#6b9bff;--line:#2a3447}
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);font:18px/1.55 "Segoe UI",system-ui,-apple-system,sans-serif}
  .wrap{max-width:900px;margin:0 auto;padding:24px 16px 64px}
  header{display:flex;gap:18px;align-items:center;margin:8px 0 22px}
  header img{width:88px;height:88px;border-radius:16px;box-shadow:0 4px 14px rgba(0,0,0,.25)}
  h1{margin:0;font-size:1.9rem;line-height:1.2}
  .sub{margin:4px 0 0;color:var(--muted)}
  h2{font-size:1.45rem;margin:38px 0 12px;display:flex;align-items:center;gap:10px}
  h2 .tag{font-size:.8rem;font-weight:700;letter-spacing:.04em;text-transform:uppercase;background:var(--blue);color:#fff;padding:3px 10px;border-radius:999px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px 20px;margin:14px 0}
  ol.steps{list-style:none;counter-reset:s;margin:0;padding:0}
  ol.steps>li{counter-increment:s;position:relative;padding:6px 0 6px 52px;margin:10px 0}
  ol.steps>li::before{content:counter(s);position:absolute;left:0;top:4px;width:38px;height:38px;border-radius:50%;background:var(--red);color:#fff;font-weight:700;display:grid;place-items:center}
  figure{margin:12px 0 4px}
  figure img{width:100%;height:auto;border-radius:12px;border:1px solid var(--line);display:block}
  figcaption{color:var(--muted);font-size:.92rem;margin-top:6px}
  .legend{list-style:none;margin:12px 0 0;padding:0;display:grid;gap:8px}
  .legend li{display:flex;gap:12px;align-items:flex-start}
  .legend b.n{flex:none;width:28px;height:28px;border-radius:50%;background:var(--red);color:#fff;display:grid;place-items:center;font-size:.9rem}
  .tip{border-left:5px solid var(--blue);background:color-mix(in srgb,var(--blue) 10%,transparent);padding:10px 14px;border-radius:0 10px 10px 0;margin:14px 0}
  .warn{border-left-color:var(--red);background:color-mix(in srgb,var(--red) 9%,transparent)}
  table{width:100%;border-collapse:collapse;font-size:.98rem}
  td,th{border-top:1px solid var(--line);padding:10px 8px;text-align:left;vertical-align:top}
  th{color:var(--muted);font-weight:600;border-top:0}
  kbd{background:var(--card);border:1px solid var(--line);border-bottom-width:3px;border-radius:6px;padding:1px 7px;font:inherit;font-size:.92em}
  video{width:100%;border-radius:12px;background:#000;display:block}
  .big{font-size:1.15rem}
  footer{margin-top:40px;text-align:center;color:var(--muted)}
  @media print{body{background:#fff;color:#000}.card{break-inside:avoid}video,.video{display:none}}
</style>
</head>
<body>
<div class="wrap">

<header>
  <img src="__ICON__" alt="Rylee Study Tutor icon">
  <div>
    <h1>Rylee's Study Tutor</h1>
    <p class="sub">Quick guide &middot; about 2 minutes the first time, then it's just one double-click.</p>
  </div>
</header>

<div class="card video">
  <b class="big">Watch the short video (about 1&frac12; minutes)</b>
  <video controls preload="metadata" poster="__POSTER__">
    <source src="Rylee_Study_Tutor_how_to.mp4" type="video/mp4">
    Your browser can't play the video here &mdash; open <b>Rylee_Study_Tutor_how_to.mp4</b> from the same folder.
  </video>
</div>

<h2><span class="tag">First time only</span> Set it up on your computer</h2>
<div class="card">
<ol class="steps">
  <li><b>Plug in the study drive.</b> Wait a few seconds for Windows to find it.</li>
  <li><b>Open the drive</b> in File Explorer, open the folder <b>CSEC_AI_STUDY_PARTNER</b>, then <b>double-click &ldquo;Install Study Tutor&rdquo;</b>.
    <figure><img src="__EXPLORER__" alt="File Explorer showing the file Install Study Tutor.bat highlighted"><figcaption>This is the file to double-click.</figcaption></figure></li>
  <li><b>Wait about 20 seconds.</b> A black window opens and the page may look blank at first &mdash; that's normal. Your web browser then opens the Study Tutor by itself, and the black window tells you it added an icon to your Desktop.</li>
  <li><b>Look at your Desktop.</b> You now have a <b>Rylee Study Tutor</b> icon.
    <figure><img src="__ICON_STEP__" alt="Desktop with the Rylee Study Tutor icon"><figcaption>You only do steps 1&ndash;4 once on each computer.</figcaption></figure></li>
</ol>
</div>

<h2><span class="tag">Every day</span> Starting the Study Tutor</h2>
<div class="card">
<ol class="steps">
  <li><b>Plug in the study drive</b> and wait a few seconds.</li>
  <li><b>Double-click the Rylee Study Tutor icon</b> on your Desktop.</li>
  <li><b>Wait about 20 seconds.</b> Your browser opens the Study Tutor.</li>
</ol>
<div class="tip">If a black window says <b>&ldquo;The study drive is not plugged in&rdquo;</b>, plug the drive in, wait a few seconds, and click the icon again.</div>
</div>

<h2><span class="tag">Using it</span> The four screens</h2>

<div class="card">
<b class="big">1. Welcome &mdash; start here</b>
<figure><img src="__WELCOME__" alt="Welcome page with numbered buttons"></figure>
<ul class="legend">
  <li><b class="n">1</b><span><b>Pick your subject</b> from the list on the left.</span></li>
  <li><b class="n">2</b><span><b>Continue studying</b> &mdash; picks up where you left off.</span></li>
  <li><b class="n">3</b><span><b>Browse all topics</b> &mdash; choose any topic yourself.</span></li>
  <li><b class="n">4</b><span><b>Practice with a past paper</b> &mdash; real exam questions.</span></li>
  <li><b class="n">5</b><span><b>Ask the tutor a question</b> &mdash; opens Tutor Chat.</span></li>
</ul>
</div>

<div class="card">
<b class="big">2. Study &mdash; lessons, questions and marks</b>
<figure><img src="__STUDY__" alt="Study page with the list of topics"></figure>
<ul class="legend">
  <li><b class="n">1</b><span><b>Jump to a topic:</b> choose it from the list and press <b>Go</b>.</span></li>
  <li><b class="n">2</b><span>Or <b>click a section</b> to open it and pick a topic.</span></li>
  <li><b class="n">3</b><span><b>Change subject</b> here at any time.</span></li>
</ul>
<p>Read the short lesson, then press <b>Ready for the question</b> and type your answer. You get your marks, what you missed, and <b>one chance to try again</b>. Some topics also have a <b>Watch on YouTube</b> video (needs the internet).</p>
</div>

<div class="card">
<b class="big">3. Quiz &mdash; exam-style practice</b>
<figure><img src="__QUIZ__" alt="Quiz page with the question list open"></figure>
<ul class="legend">
  <li><b class="n">1</b><span><b>Past Paper</b> = real CXC questions. <b>Syllabus Practice</b> = questions on a topic you choose.</span></li>
  <li><b class="n">2</b><span>Choose the <b>paper</b>.</span></li>
  <li><b class="n">3</b><span>Choose a <b>question</b> from the list.</span></li>
  <li><b class="n">4</b><span>Press <b>Load Question</b>, type your answer and press <b>Submit</b>. Marking takes a few seconds.</span></li>
</ul>
</div>

<div class="card">
<b class="big">4. Tutor Chat &mdash; ask a question</b>
<figure><img src="__CHAT__" alt="Tutor Chat page"></figure>
<ul class="legend">
  <li><b class="n">1</b><span>Check the <b>subject</b>.</span></li>
  <li><b class="n">2</b><span><b>Teach</b> explains a topic. <b>Quiz</b> asks you questions.</span></li>
  <li><b class="n">3</b><span><b>Type your question</b> here and press Enter.</span></li>
  <li><b class="n">4</b><span>Or tap one of the <b>examples</b>.</span></li>
</ul>
<div class="tip warn"><b>Good to know:</b> the tutor looks for the <b>closest topic</b> in your syllabus and shows its lesson. If the answer isn't about what you asked, go to <b>Study &rarr; Browse all topics</b> and pick the topic yourself &mdash; and tell Dad.</div>
</div>

<h2><span class="tag">Finished?</span> Shutting down safely</h2>
<div class="card">
<ol class="steps">
  <li><b>Close the browser tab.</b></li>
  <li><b>Close the black windows</b> &mdash; one called <b>Rylee Study Tutor</b>, and a small one called <b>CSEC Study</b> on your taskbar.</li>
  <li>In File Explorer, <b>right-click the study drive &rarr; Eject</b>, then unplug it.</li>
</ol>
<div class="tip">If Windows says the drive is &ldquo;in use&rdquo;, a black window is still open. Close it and try Eject again.</div>
</div>

<h2>If something goes wrong</h2>
<div class="card">
<table>
  <tr><th>What you see</th><th>What to do</th></tr>
  <tr><td>The page looks old, or a button is missing</td><td>Press <kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>R</kbd> to refresh it properly.</td></tr>
  <tr><td>A blank page right after starting</td><td>Wait 20 seconds, then press <kbd>F5</kbd>.</td></tr>
  <tr><td>&ldquo;The study drive is not plugged in&rdquo;</td><td>Plug it in, wait a few seconds, click the icon again.</td></tr>
  <tr><td>Marking shows an error (mostly Maths or number questions)</td><td>Some marking uses the internet. Check your Wi-Fi and tell Dad.</td></tr>
  <tr><td>The icon doesn't open anything</td><td>Make sure the drive is plugged in, or open the drive and double-click <b>Install Study Tutor</b> again.</td></tr>
  <tr><td>Anything else</td><td>Tell Dad &mdash; he can fix it.</td></tr>
</table>
</div>

<footer>Made with love, for Rylee.</footer>
</div>
</body>
</html>
"""

out = (
    HTML.replace("__ICON__", b64("icon_header.jpg"))
    .replace("__POSTER__", b64("poster.jpg"))
    .replace("__EXPLORER__", b64("step_explorer.jpg"))
    .replace("__ICON_STEP__", b64("step_icon.jpg"))
    .replace("__WELCOME__", b64("app_welcome.jpg"))
    .replace("__STUDY__", b64("app_study.jpg"))
    .replace("__QUIZ__", b64("app_quiz.jpg"))
    .replace("__CHAT__", b64("app_chat.jpg"))
)
target = HERE / "Rylee_Study_Tutor_Guide.html"
target.write_text(out, encoding="utf-8")
print(f"wrote {target} ({target.stat().st_size/1024:.0f} KB)")
