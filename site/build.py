#!/usr/bin/env python3
"""Generate the teaching website's pages from catalog.yml.

    python site/build.py      # writes generated pages and images into site/
    quarto render site        # builds site/_site

Only files under site/ are written. The notebooks and PDFs in the repo are read
and never modified. Notebooks are NOT executed: Quarto shows the outputs already
saved in each notebook (`execute: enabled: false` in _quarto.yml).

Needs: Python 3.9+, PyYAML, Pillow, Ghostscript (`gs`) for the PDF page images.
"""
from __future__ import annotations

import base64
import copy
import html
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.parse import quote

import yaml
from PIL import Image

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
GEN_DIRS = ["notebooks", "notes", "topics", "files", "_gen"]
IMG_DIR = SITE / "assets" / "gen"          # page images + thumbnails (cached)

ERA = {
    "q2": ("Qiskit 2.x", "era-q2"),
    "q1": ("Qiskit 1.x", "era-q1"),
    "legacy": ("Legacy · pre-1.0", "era-legacy"),
}
KIND = {
    "notebook": ("Notebook", "kind-nb"),
    "notes": ("Handwritten notes", "kind-notes"),
    "slides": ("Slides", "kind-slides"),
    "exercise": ("Exercise", "kind-ex"),
}
NOTE_WIDTH, THUMB_WIDTH = 1100, 480


# --------------------------------------------------------------------------- helpers
def esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def md_inline_code(s: str) -> str:
    """`code` → <code>code</code> for text placed inside raw HTML."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(s))


def yaml_str(s: str) -> str:
    return json.dumps(str(s), ensure_ascii=False)  # JSON strings are valid YAML


def is_pdf(item) -> bool:
    return item["file"].lower().endswith(".pdf")


def page_href(item, prefix: str) -> str:
    folder = "notebooks" if not is_pdf(item) else "notes"
    return f"{prefix}{folder}/{item['slug']}.html"


def thumb_rel(item) -> str:
    return f"assets/gen/thumbs/{item['slug']}.jpg"


def gh_blob(cat, path: str) -> str:
    s = cat["site"]
    return f"https://github.com/{s['github_repo']}/blob/{s['branch']}/{quote(path)}"


def gh_raw(cat, path: str) -> str:
    s = cat["site"]
    return f"https://raw.githubusercontent.com/{s['github_repo']}/{s['branch']}/{quote(path)}"


def colab(cat, path: str) -> str:
    s = cat["site"]
    return f"https://colab.research.google.com/github/{s['github_repo']}/blob/{s['branch']}/{quote(path)}"


def qbraid(cat) -> str:
    return f"https://account.qbraid.com?gitHubUrl=https://github.com/{cat['site']['github_repo']}.git"


def youtube_id(url: str) -> str | None:
    m = re.search(r"(?:youtu\.be/|v=)([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else None


def save_jpeg(img: Image.Image, dest: Path, width: int, quality: int = 80) -> None:
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, "white")
        bg.paste(img, mask=img.split()[-1])
        img = bg
    img = img.convert("RGB")
    if img.width > width:
        img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, "JPEG", quality=quality, optimize=True, progressive=True)


def html_block(s: str) -> str:
    return "\n```{=html}\n" + s.strip() + "\n```\n"


# --------------------------------------------------------------------------- PDFs
def render_pdf(item) -> int:
    """Render every page to JPEG (cached by mtime). Returns the page count."""
    src = ROOT / item["file"]
    out = IMG_DIR / "notes" / item["slug"]
    stamp = out / ".source-mtime"
    if stamp.exists() and stamp.read_text() == str(src.stat().st_mtime_ns):
        return len(list(out.glob("p*.jpg")))
    if shutil.which("gs") is None:
        sys.exit("Ghostscript (gs) is needed to render PDF pages: brew install ghostscript / apt install ghostscript")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["gs", "-q", "-dSAFER", "-dNOPAUSE", "-dBATCH", "-sDEVICE=png16m", "-r110",
             "-dTextAlphaBits=4", "-dGraphicsAlphaBits=4", f"-sOutputFile={tmp}/p%03d.png", str(src)],
            check=True)
        pages = sorted(Path(tmp).glob("p*.png"))
        for i, p in enumerate(pages, 1):
            with Image.open(p) as im:
                save_jpeg(im, out / f"p{i:02d}.jpg", NOTE_WIDTH, 78)
                if i == 1:
                    save_jpeg(im, IMG_DIR / "thumbs" / f"{item['slug']}.jpg", THUMB_WIDTH, 75)
    stamp.write_text(str(src.stat().st_mtime_ns))
    return len(pages)


# --------------------------------------------------------------------------- cards
def badges(item) -> str:
    k_label, k_cls = KIND[item["kind"]]
    out = [f'<span class="tb {k_cls}">{k_label}</span>']
    if item.get("era"):
        e_label, e_cls = ERA[item["era"]]
        out.append(f'<span class="tb {e_cls}">{e_label}</span>')
    if item.get("level"):
        out.append(f'<span class="tb lvl">{esc(item["level"])}</span>')
    return "".join(out)


def card(item, prefix: str, cat, why: str | None = None, step: int | None = None) -> str:
    topics = " ".join(item["topics"])
    era = item.get("era", "none")
    used = ""
    if item.get("events"):
        names = [cat["_events"][e]["title"] for e in item["events"]]
        used = f'<div class="tcard-used">Used in: {esc("; ".join(names))}</div>'
    step_html = f'<span class="tcard-step">{step}</span>' if step else ""
    why_html = f'<div class="tcard-why">{esc(why)}</div>' if why else ""
    return f"""
<a class="tcard" href="{page_href(item, prefix)}" data-topics="{topics}" data-kind="{item['kind']}" data-era="{era}">
  <div class="tcard-img">{step_html}<img src="{prefix}{thumb_rel(item)}" alt="" loading="lazy"></div>
  <div class="tcard-body">
    <div class="tcard-badges">{badges(item)}</div>
    <div class="tcard-title">{esc(item['title'])}</div>
    {why_html}
    <div class="tcard-desc">{md_inline_code(item['description'])}</div>
    {used}
  </div>
</a>"""


def grid(cards: list[str], cls: str = "") -> str:
    return f'<div class="tgrid {cls}">' + "".join(cards) + "</div>"


def video_cards(videos) -> str:
    out = []
    for v in videos:
        vid = youtube_id(v["url"])
        img = f'<img src="https://img.youtube.com/vi/{vid}/hqdefault.jpg" alt="" loading="lazy">' if vid else ""
        out.append(f"""
<a class="tcard vcard" href="{esc(v['url'])}" target="_blank" rel="noopener">
  <div class="tcard-img">{img}<span class="vplay" aria-hidden="true">▶</span></div>
  <div class="tcard-body">
    <div class="tcard-badges"><span class="tb kind-video">Video</span><span class="tb lvl">{esc(v['tag'])}</span></div>
    <div class="tcard-title">{esc(v['title'])}</div>
  </div>
</a>""")
    return grid(out)


def buttons(item, cat, prefix: str) -> str:
    f = item["file"]
    b = []
    if is_pdf(item):
        size = (ROOT / f).stat().st_size / 1e6
        b.append(f'<a class="tbtn primary" href="{prefix}files/{item["slug"]}.pdf" target="_blank">Open PDF ({size:.1f} MB)</a>')
        b.append(f'<a class="tbtn" href="{gh_blob(cat, f)}" target="_blank">View on GitHub</a>')
    else:
        b.append(f'<a class="tbtn primary" href="{gh_raw(cat, f)}" download>Download .ipynb</a>')
        b.append(f'<a class="tbtn" href="{gh_blob(cat, f)}" target="_blank">View on GitHub</a>')
        if item.get("era") != "legacy":
            b.append(f'<a class="tbtn" href="{colab(cat, f)}" target="_blank">Open in Colab</a>')
            b.append(f'<a class="tbtn" href="{qbraid(cat)}" target="_blank" title="Clones the whole repository into qBraid Lab">Launch on qBraid</a>')
    return '<div class="tbtns">' + "".join(b) + "</div>"


def related_block(item, cat, prefix: str) -> str:
    slugs = list(item.get("related", []))
    # also anything that lists this item as related
    slugs += [o["slug"] for o in cat["items"] if item["slug"] in o.get("related", []) and o["slug"] not in slugs]
    if item.get("superseded_by") and item["superseded_by"] not in slugs:
        slugs.insert(0, item["superseded_by"])
    if not slugs:
        return ""
    cards = [card(cat["_items"][s], prefix, cat) for s in slugs if s != item["slug"]]
    return "\n## Goes well with\n" + html_block(grid(cards, "compact"))


def meta_html(item, cat, prefix: str) -> str:
    """Badges, buttons and the evidence line shown under the page title."""
    parts = [f'<div class="tmeta"><div class="tcard-badges">{badges(item)}</div>']
    topic_links = " · ".join(
        f'<a href="{prefix}topics/{t}.html">{esc(cat["_topics"][t]["title"])}</a>' for t in item["topics"])
    parts.append(f'<div class="tmeta-line">Topic: {topic_links}</div>')
    if item.get("authors"):
        parts.append(f'<div class="tmeta-line">{esc(item["authors"])}</div>')
    if item.get("evidence"):
        parts.append(f'<div class="tmeta-line">Qiskit version: {md_inline_code(item["evidence"])} '
                     f'<a class="badge-help" href="{prefix}setup.html#reading-the-badges">What the badges mean</a></div>')
    if item.get("events"):
        names = ", ".join(cat["_events"][e]["title"] for e in item["events"])
        parts.append(f'<div class="tmeta-line">Used in: <a href="{prefix}courses.html">{esc(names)}</a></div>')
    parts.append(buttons(item, cat, prefix))
    parts.append("</div>")
    return "".join(parts)


def callouts_md(item, cat, prefix: str) -> str:
    out = []
    if item.get("era") == "legacy":
        new = cat["_items"].get(item.get("superseded_by", ""))
        link = f" A current version is [{new['title']}]({prefix}notebooks/{new['slug']}.html)." if new else ""
        out.append(f"::: {{.callout-important}}\n## Legacy notebook, kept for reference\n"
                   f"This notebook was written for Qiskit before 1.0 and will not run on current Qiskit as is. "
                   f"The outputs below are the ones saved when it was taught.{link}\n:::\n")
    if item.get("issues"):
        lines = "\n".join(f"- {i}" for i in item["issues"])
        out.append(f"::: {{.callout-warning collapse=\"false\"}}\n## Known issues when running it today\n{lines}\n:::\n")
    if item.get("page_note"):
        out.append(f"::: {{.callout-note}}\n{item['page_note']}\n:::\n")
    return "\n".join(out)


# --------------------------------------------------------------------------- notebooks
def new_cell(cell_type: str, text: str, minor: int) -> dict:
    c = {"cell_type": cell_type, "metadata": {}, "source": text.splitlines(keepends=True)}
    if minor >= 5:
        c["id"] = uuid.uuid4().hex[:8]
    return c


def first_png(nb, index: int) -> bytes | None:
    n = 0
    for c in nb["cells"]:
        for o in c.get("outputs", []):
            data = o.get("data", {}).get("image/png")
            if data:
                if n == index:
                    return base64.b64decode("".join(data) if isinstance(data, list) else data)
                n += 1
    return None


def build_notebook(item, cat) -> None:
    src = ROOT / item["file"]
    nb = json.loads(src.read_text(encoding="utf-8"))
    minor = nb.get("nbformat_minor", 4)

    png = first_png(nb, item.get("thumb_output", 0))
    if png:
        with Image.open(io.BytesIO(png)) as im:
            save_jpeg(im, IMG_DIR / "thumbs" / f"{item['slug']}.jpg", THUMB_WIDTH, 80)

    out = copy.deepcopy(nb)
    # The page title comes from the catalog, so drop the notebook's own first heading
    if not item.get("keep_heading"):
        for c in out["cells"]:
            if c["cell_type"] != "markdown":
                continue
            lines = "".join(c["source"]).splitlines()
            if lines and lines[0].lstrip().startswith("#"):
                c["source"] = "\n".join(lines[1:]).lstrip("\n").splitlines(keepends=True)
            break

    front = (
        "---\n"
        f"title: {yaml_str(item['title'])}\n"
        f"description: {yaml_str(item['description'])}\n"
        f"image: ../{thumb_rel(item)}\n"
        f"categories: {json.dumps([cat['_topics'][t]['title'] for t in item['topics']])}\n"
        "---\n"
    )
    header = html_block(meta_html(item, cat, "../")) + "\n" + callouts_md(item, cat, "../")
    footer = related_block(item, cat, "../")
    cells = [new_cell("raw", front, minor), new_cell("markdown", header, minor)] + out["cells"]
    if footer:
        cells.append(new_cell("markdown", footer, minor))
    out["cells"] = cells
    dest = SITE / "notebooks" / f"{item['slug']}.ipynb"
    dest.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")


# --------------------------------------------------------------------------- notes / slides pages
def build_pdf_page(item, cat) -> None:
    n = render_pdf(item)
    shutil.copyfile(ROOT / item["file"], SITE / "files" / f"{item['slug']}.pdf")
    imgs = "\n".join(
        f'![Page {i} of {n}](../assets/gen/notes/{item["slug"]}/p{i:02d}.jpg){{.note-page .lightbox group="{item["slug"]}" loading="lazy"}}'
        for i in range(1, n + 1))
    layout = "slides" if item["kind"] == "slides" else "pages"
    body = f"""---
title: {yaml_str(item['title'])}
description: {yaml_str(item['description'])}
image: ../{thumb_rel(item)}
categories: {json.dumps([cat['_topics'][t]['title'] for t in item['topics']])}
lightbox: auto
toc: false
---
{html_block(meta_html(item, cat, "../"))}

<p class="note-hint">{n} page{'s' if n != 1 else ''}. Click a page to enlarge it; use the arrow keys to move between pages.</p>

::: {{.note-{layout}}}
{imgs}
:::
{related_block(item, cat, "../")}
"""
    (SITE / "notes" / f"{item['slug']}.qmd").write_text(body, encoding="utf-8")


# --------------------------------------------------------------------------- listing pages
def kind_order(item) -> int:
    return {"notebook": 0, "notes": 1, "slides": 1, "exercise": 2}[item["kind"]]


def build_topic(topic, cat) -> None:
    tid = topic["id"]
    mine = [i for i in cat["items"] if tid in i["topics"]]
    home = [i for i in mine if i["topics"][0] == tid]
    elsewhere = [i for i in mine if i["topics"][0] != tid]
    sections = [
        ("Notebooks", [i for i in home if i["kind"] == "notebook"]),
        ("Handwritten notes & slides", [i for i in home if i["kind"] in ("notes", "slides")]),
        ("Exercises & challenges", [i for i in home if i["kind"] == "exercise"]),
        ("Also useful for this topic", elsewhere),
    ]
    vids = [v for v in cat.get("videos", []) if v.get("topic") == tid]
    parts = [f"---\ntitle: {yaml_str(topic['title'])}\ndescription: {yaml_str(topic['blurb'])}\ntoc: false\n---\n"]
    if vids:
        parts.append("## Video lectures\n" + html_block(video_cards(vids)))
    for name, items in sections:
        if items:
            parts.append(f"## {name}\n" + html_block(grid([card(i, "../", cat) for i in items])))
    (SITE / "topics" / f"{tid}.qmd").write_text("\n".join(parts), encoding="utf-8")


def build_materials(cat) -> None:
    def chips(group, options):
        b = [f'<button class="chip active" data-group="{group}" data-value="all">All</button>']
        b += [f'<button class="chip" data-group="{group}" data-value="{v}">{esc(lbl)}</button>' for v, lbl in options]
        return f'<div class="chips" role="group" aria-label="{group}">' + "".join(b) + "</div>"

    topics = [(t["id"], t["title"]) for t in cat["topics"]]
    kinds = [("notebook", "Notebooks"), ("notes", "Handwritten notes"), ("slides", "Slides"), ("exercise", "Exercises")]
    eras = [("q2", "Qiskit 2.x"), ("q1", "Qiskit 1.x"), ("legacy", "Legacy")]
    items = sorted(cat["items"], key=lambda i: ([t["id"] for t in cat["topics"]].index(i["topics"][0]), kind_order(i)))
    filters = f"""
<div class="filters">
  <div class="filter-row"><span class="filter-label">Topic</span>{chips('topic', topics)}</div>
  <div class="filter-row"><span class="filter-label">Type</span>{chips('kind', kinds)}</div>
  <div class="filter-row"><span class="filter-label">Qiskit</span>{chips('era', eras)}</div>
  <div class="filter-count" aria-live="polite"></div>
</div>"""
    script = """
<script>
(function () {
  const state = {topic: 'all', kind: 'all', era: 'all'};
  const cards = Array.from(document.querySelectorAll('#all-materials .tcard'));
  const count = document.querySelector('.filter-count');
  function apply() {
    let n = 0;
    cards.forEach(c => {
      const ok = (state.topic === 'all' || c.dataset.topics.split(' ').includes(state.topic)) &&
                 (state.kind === 'all' || c.dataset.kind === state.kind) &&
                 (state.era === 'all' || c.dataset.era === state.era);
      c.hidden = !ok; if (ok) n++;
    });
    count.textContent = n + ' of ' + cards.length + ' items';
  }
  document.querySelectorAll('.chips .chip').forEach(b => b.addEventListener('click', () => {
    state[b.dataset.group] = b.dataset.value;
    document.querySelectorAll('.chip[data-group="' + b.dataset.group + '"]').forEach(x => x.classList.toggle('active', x === b));
    apply();
  }));
  apply();
})();
</script>"""
    body = (f"---\ntitle: All materials\ndescription: Every notebook, set of handwritten notes, slide deck and exercise, with filters.\ntoc: false\n---\n"
            + html_block(filters + f'<div id="all-materials">{grid([card(i, "", cat) for i in items])}</div>' + script))
    (SITE / "materials.qmd").write_text(body, encoding="utf-8")


def build_courses(cat) -> None:
    parts = ["---\ntitle: Courses & workshops\ndescription: My teaching positions, courses and workshops, and the materials used in each.\ntoc: true\n---\n"]
    for ev in cat["events"]:
        used = [i for i in cat["items"] if ev["id"] in i.get("events", [])]
        meta = " · ".join(str(x) for x in [ev.get("where"), ev.get("when")] if x)
        parts.append(f"## {ev['title']}\n")
        if meta:
            parts.append(f"[{meta}]{{.course-meta}}\n")
        if ev.get("link"):
            parts.append(f"[{ev.get('link_text', 'Link')} →]({ev['link']}){{target=\"_blank\"}}\n")
        if ev.get("note"):
            parts.append(ev["note"] + "\n")
        if used:
            parts.append(html_block(grid([card(i, "", cat) for i in used], "compact")))
    (SITE / "courses.qmd").write_text("\n".join(parts), encoding="utf-8")


def build_home_includes(cat) -> None:
    gen = SITE / "_gen"
    start = [card(cat["_items"][s["slug"]], "", cat, why=s.get("why"), step=n)
             for n, s in enumerate(cat["start_here"], 1)]
    (gen / "start-here.md").write_text(html_block(grid(start, "path")), encoding="utf-8")

    tcards = []
    for t in cat["topics"]:
        items = [i for i in cat["items"] if t["id"] in i["topics"]]
        nnb = sum(i["kind"] == "notebook" for i in items)
        nnotes = sum(i["kind"] in ("notes", "slides") for i in items)
        nex = sum(i["kind"] == "exercise" for i in items)
        counts = " · ".join(x for x in [
            f"{nnb} notebook{'s' if nnb != 1 else ''}" if nnb else "",
            f"{nnotes} notes/slides" if nnotes else "",
            f"{nex} exercise{'s' if nex != 1 else ''}" if nex else ""] if x)
        cover = next((i for i in items if i["topics"][0] == t["id"]), items[0])
        tcards.append(f"""
<a class="tcard topic-card" href="topics/{t['id']}.html">
  <div class="tcard-img"><img src="{thumb_rel(cover)}" alt="" loading="lazy"></div>
  <div class="tcard-body">
    <div class="tcard-title">{esc(t['title'])}</div>
    <div class="tcard-desc">{esc(t['blurb'])}</div>
    <div class="tcard-used">{counts}</div>
  </div>
</a>""")
    (gen / "topics.md").write_text(html_block(grid(tcards)), encoding="utf-8")
    (gen / "videos.md").write_text(html_block(video_cards(cat.get("videos", []))), encoding="utf-8")


# --------------------------------------------------------------------------- main
def validate(cat) -> None:
    topic_ids = {t["id"] for t in cat["topics"]}
    event_ids = {e["id"] for e in cat["events"]}
    slugs = [i["slug"] for i in cat["items"]]
    errors = []
    if len(slugs) != len(set(slugs)):
        errors.append("duplicate slugs")
    for i in cat["items"]:
        where = f"item {i.get('slug')}"
        if not (ROOT / i["file"]).exists():
            errors.append(f"{where}: file not found: {i['file']}")
        if i["kind"] not in KIND:
            errors.append(f"{where}: unknown kind {i['kind']}")
        if not is_pdf(i) and i.get("era") not in ERA:
            errors.append(f"{where}: notebooks need era q2/q1/legacy")
        errors += [f"{where}: unknown topic {t}" for t in i["topics"] if t not in topic_ids]
        errors += [f"{where}: unknown event {e}" for e in i.get("events", []) if e not in event_ids]
        errors += [f"{where}: unknown related {r}" for r in i.get("related", []) if r not in slugs]
    errors += [f"start_here: unknown {s['slug']}" for s in cat["start_here"] if s["slug"] not in slugs]
    listed = {i["file"] for i in cat["items"]}
    untracked = [p.relative_to(ROOT).as_posix() for p in sorted(ROOT.rglob("*"))
                 if p.suffix.lower() in (".ipynb", ".pdf") and SITE not in p.parents
                 and ".git" not in p.parts and p.relative_to(ROOT).as_posix() not in listed
                 and p.relative_to(ROOT).as_posix().lower() not in {f.lower() for f in listed}]
    if errors:
        sys.exit("catalog.yml problems:\n  " + "\n  ".join(errors))
    if untracked:
        print("Note: these files are in the repo but not in catalog.yml (not on the site):\n  " + "\n  ".join(untracked))


def main() -> None:
    cat = yaml.safe_load((SITE / "catalog.yml").read_text(encoding="utf-8"))
    validate(cat)
    cat["_items"] = {i["slug"]: i for i in cat["items"]}
    cat["_topics"] = {t["id"]: t for t in cat["topics"]}
    cat["_events"] = {e["id"]: e for e in cat["events"]}

    for d in GEN_DIRS:
        shutil.rmtree(SITE / d, ignore_errors=True)
        (SITE / d).mkdir(parents=True)
    (IMG_DIR / "thumbs").mkdir(parents=True, exist_ok=True)

    for item in cat["items"]:
        print(f"  {item['kind']:9s} {item['slug']}")
        (build_pdf_page if is_pdf(item) else build_notebook)(item, cat)
    for t in cat["topics"]:
        build_topic(t, cat)
    build_materials(cat)
    build_courses(cat)
    build_home_includes(cat)
    print(f"Generated {len(cat['items'])} pages. Next: quarto render {SITE.relative_to(Path.cwd()) if SITE.is_relative_to(Path.cwd()) else SITE}")


if __name__ == "__main__":
    main()
