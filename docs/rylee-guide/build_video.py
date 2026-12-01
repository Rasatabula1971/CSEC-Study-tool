"""Builds docs/rylee-guide/Rylee_Study_Tutor_how_to.mp4 -- a captioned slideshow of the
guide (no audio). Needs Pillow and ffmpeg on PATH.

Run:  python docs/rylee-guide/build_video.py
"""
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
IMG = HERE / "img"
OUT = HERE / "Rylee_Study_Tutor_how_to.mp4"
W, H = 1280, 720
BG0, BLUE, WHITE, MUTED = (16, 22, 36), (107, 155, 255), (240, 245, 255), (170, 185, 215)


def font(size, bold=True):
    return ImageFont.truetype(rf"C:\Windows\Fonts\{'segoeuib' if bold else 'segoeui'}.ttf", size)


def base():
    im = Image.new("RGB", (W, H), BG0)
    d = ImageDraw.Draw(im)
    for y in range(H):
        d.line([(0, y), (W, y)], fill=(16 + int(14 * y / H), 22 + int(20 * y / H), 36 + int(40 * y / H)))
    return im, d


def wrap(d, text, f, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def card(path, kicker, title, body=None, icon=False):
    im, d = base()
    t_lines = wrap(d, title, font(62), 1100)
    b_lines = wrap(d, body, font(36, False), 1000) if body else []
    block = (78 * len(t_lines)) + (24 + 52 * len(b_lines) if b_lines else 0) + (62 if kicker else 0)
    top = (200 + 40 if icon else 0)
    y = max(top, (H - block) // 2 + (70 if icon else 0)) + (62 if kicker else 0)
    if icon:
        ic = Image.open(IMG / "icon_header.jpg").convert("RGB").resize((200, 200))
        im.paste(ic, (W // 2 - 100, 70))
    if kicker:
        kw = d.textlength(kicker, font=font(30)) / 2 + 24
        d.rounded_rectangle((W // 2 - kw, y - 62, W // 2 + kw, y - 10), radius=26, fill=BLUE)
        d.text((W // 2, y - 36), kicker, font=font(30), fill=(10, 20, 50), anchor="mm")
    for line in t_lines:
        d.text((W // 2, y + 40), line, font=font(62), fill=WHITE, anchor="mm")
        y += 78
    if b_lines:
        y += 24
        for line in b_lines:
            d.text((W // 2, y + 40), line, font=font(36, False), fill=MUTED, anchor="mm")
            y += 52
    im.save(path)


def shot(path, img, caption):
    im, d = base()
    s = Image.open(IMG / img).convert("RGB")
    r = min(1180 / s.width, 560 / s.height)
    s = s.resize((int(s.width * r), int(s.height * r)), Image.LANCZOS)
    im.paste(s, ((W - s.width) // 2, 28))
    d.rounded_rectangle((60, H - 118, W - 60, H - 26), radius=20, fill=(10, 14, 26))
    f = font(38)
    lines = wrap(d, caption, f, W - 160)
    yy = H - 72 - (len(lines) - 1) * 22
    for ln in lines:
        d.text((W // 2, yy), ln, font=f, fill=WHITE, anchor="mm")
        yy += 44
    im.save(path)


# (kind, args, seconds)
SLIDES = [
    ("card", (None, "Rylee's Study Tutor", "A short guide", True), 4),
    ("card", ("FIRST TIME ONLY", "Plug in the study drive", "Wait a few seconds for Windows to find it."), 5),
    ("shot", ("step_explorer.jpg", 'Open the drive, then double-click "Install Study Tutor"'), 7),
    ("card", ("FIRST TIME ONLY", "Wait about 20 seconds",
              "A black window opens and the page may look blank. That is normal. Your browser opens by itself."), 7),
    ("shot", ("step_icon.jpg", "Now you have a Desktop icon - you only do this once"), 6),
    ("card", ("EVERY DAY", "Plug in  >  double-click the icon  >  wait 20 seconds"), 6),
    ("shot", ("app_welcome.jpg", "Welcome: pick your subject, then choose what to do"), 7),
    ("shot", ("app_study.jpg", "Study: pick a topic, read the lesson, answer the question, see your marks"), 7),
    ("shot", ("app_quiz.jpg", "Quiz: real CXC past-paper questions, marked for you"), 7),
    ("shot", ("app_chat.jpg", "Tutor Chat: ask a question. If the answer is off-topic, pick the topic in Study instead"), 8),
    ("card", ("WHEN YOU ARE DONE", "Close the browser and the black windows, then Eject the drive"), 6),
    ("card", (None, "Need help? Ask Dad.", "Made with love, for Rylee.", True), 5),
]

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    lines = []
    for i, (kind, args, secs) in enumerate(SLIDES, 1):
        p = tmp / f"{i:02d}.png"
        (card if kind == "card" else shot)(p, *args)
        lines += [f"file '{p.as_posix()}'", f"duration {secs}"]
    lines.append(f"file '{(tmp / f'{len(SLIDES):02d}.png').as_posix()}'")
    (tmp / "list.txt").write_text("\n".join(lines), encoding="ascii")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"),
         "-vf", "fps=25,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "23",
         "-movflags", "+faststart", str(OUT)],
        check=True,
    )
print(f"wrote {OUT} ({OUT.stat().st_size/1024/1024:.2f} MB, {sum(s for *_, s in SLIDES)} s)")
