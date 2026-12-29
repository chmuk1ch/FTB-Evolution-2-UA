"""Build the project Pages directory with Python 3.11+ and no dependencies."""
import argparse
import hashlib
import json
import os
import re
import shutil
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import urljoin
from urllib.request import urlopen

from releases import GITHUB, URL, fetch, select

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT.parent / "docs" / "assets"
OUTPUT = ROOT / "_site"
HOME = urljoin(URL, "/")
REPORT = GITHUB + "/issues/new?template=bug_report.yml"
GUIDE = GITHUB + "/blob/main/docs/INSTALL_UK.md"
TITLE = "FTB Evolution 2 українською — завантажити українізатор | Evolution 2 UA"

# Each entry has a thumbnail, a reading view and the original full frame.
SCREENS = (
    ("guide", "Початок пригоди", "Підказка персонажа про портал і стрибок із піраміди"),
    ("welcome", "Книга завдань", "Вступ до FTB Evolution 2 із завданнями та винагородами"),
    ("board", "Прогрес команди", "Табло «Очікування команди» у стартовій піраміді"),
    ("honey", "На запах меду", "Завдання про перлину Енду та подорож у Бджолиний вимір"),
    ("machine", "Цифрова коптильня", "Панель цифрової коптильні та інвентар гравця"),
    ("nautec", "Ласкаво просимо до NauTec", "Сторінка про підводні руїни NauTec і водний каталізатор"),
)


def icon(name):
    return f'<svg class="icon" aria-hidden="true"><use href="assets/icons.svg#{name}"></use></svg>'


def asset_bytes(path):
    """Use the same bytes for URLs and published files on Windows and Linux."""
    data = path.read_bytes()
    return data.replace(b"\r\n", b"\n") if path.suffix in {".js", ".css", ".svg", ".txt"} else data


def asset(path):
    digest = hashlib.sha256(asset_bytes(ROOT / path)).hexdigest()
    return f"{path}?v={digest[:12]}"


def thumbnail(slug, caption, alt):
    prefix = f"assets/screens/{slug}"
    detail = asset(prefix + "-detail.webp")
    small = asset(prefix + "-sm.webp")
    return (
        f'<a href="{prefix}.webp" data-caption="{escape(caption)}" data-detail="{detail}" '
        f'aria-label="Збільшити знімок «{escape(caption)}»" aria-haspopup="dialog">'
        f'<img src="{small}" alt="{escape(alt)}" '
        f'width="448" height="280" fetchpriority="low" loading="lazy" decoding="async">'
        f'{icon("screen-full")}</a>'
    )


def downloads(current, older):
    # One option per pack. A withdrawn build can only link to its warning.
    packs = {current.pack}
    rows = []
    for release in older:
        if release.pack in packs:
            continue
        packs.add(release.pack)
        if release.warning:
            action = f'<a href="{release.page}">Застереження {icon("arrow-up-right")}</a>'
            warning = f'<small>{escape(release.changes[0])}</small>'
        else:
            action = (f'<a href="{release.jar}" aria-label="Завантажити {release.version} .jar '
                      f'для модпаку {release.pack}">{icon("download")} {release.version} .jar</a>')
            warning = ""
        rows.append(f'<li><strong>FTB Evolution 2 {release.pack}</strong>{action}{warning}</li>')
    if not rows:
        return ""
    return ('<details class="versions"><summary>Інші версії ' + icon("chevron-down")
            + '</summary><ul>' + "".join(rows) + '</ul>'
            + f'<a href="{GUIDE}#оновлення-й-видалення">Сумісність версій {icon("arrow-up-right")}</a></details>')


def history(older):
    rows = []
    for r in older:
        text = escape(r.changes[0]) if r.changes else ""
        if r.warning:
            text = '<strong>Застереження.</strong> ' + text
        rows.append(f'<li><a href="{r.page}">{r.version} · FTB Evolution 2 {r.pack}</a>'
                    f'<time datetime="{r.date}">{r.published:%d.%m.%Y}</time><p>{text}</p></li>')
    if not rows:
        return ""
    return ('<details class="history"><summary>Історія оновлень ' + icon("chevron-down")
            + '</summary><ol>' + "".join(rows) + '</ol></details>')


def render(current, older, verification=""):
    if verification and not re.fullmatch("[A-Za-z0-9_-]{1,256}", verification):
        raise ValueError("Provide only the Google HTML tag content value")
    verify = f'<meta name="google-site-verification" content="{verification}">' if verification else ""
    description = (f"Українізатор FTB Evolution 2 {current.pack} для Minecraft Java {current.minecraft}. "
                   f"Завантаж Evolution 2 UA {current.version} з перекладом квестів, книг і меню. "
                   "Інструкція та скріншоти з гри.")
    schema = {
        "@context": "https://schema.org", "@type": "SoftwareApplication", "@id": URL + "#app",
        "mainEntityOfPage": {"@type": "WebPage", "@id": URL,
                             "isPartOf": {"@id": HOME + "#website"}},
        "isAccessibleForFree": True,
        "name": "Evolution 2 UA", "alternateName": "FTB Evolution 2 Ukrainian translation",
        "url": URL, "image": URL + "social-preview.jpg", "description": description,
        "softwareVersion": current.version, "applicationCategory": "GameApplication",
        "softwareRequirements": (f"FTB Evolution 2 {current.pack}, Minecraft Java Edition "
                                 f"{current.minecraft}, NeoForge {current.loader}"),
        "inLanguage": "uk",
        "downloadUrl": current.jar, "fileSize": f"{current.size} bytes",
        "datePublished": current.date, "releaseNotes": current.page,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "UAH"},
    }
    changes = "".join(f"<li>{escape(line)}</li>" for line in current.changes)
    if not changes:
        changes = f'<li><a href="{current.page}">Опис випуску на GitHub</a></li>'
    return Template((ROOT / "index.html").read_text(encoding="utf-8")).substitute(
        home=HOME, canonical=URL, title=TITLE, description=description, verification=verify,
        stylesheet=asset("site.css"), gallery_js=asset("gallery.js"),
        structured=json.dumps(schema, ensure_ascii=False, indent=2).replace("<", "\\u003c"),
        github=GITHUB, report=REPORT, guide=GUIDE,
        release=current.page, version=current.version, pack=current.pack, minecraft=current.minecraft,
        loader=current.loader, jar=current.jar, size=f"{current.size / 1_000_000:.2f}".replace(".", ","),
        date=current.date, updated=f"{current.published:%d.%m.%Y}", downloads=downloads(current, older),
        changes=changes, history=history(older),
        screenshots="\n".join(thumbnail(*shot) for shot in SCREENS),
    )


def verify_download(current):
    # No authorization header on the download. Verify the same URL a visitor receives.
    sha = hashlib.sha256()
    size = 0
    with urlopen(current.jar, timeout=60) as stream:
        while block := stream.read(128 * 1024):
            size += len(block)
            sha.update(block)
    if size != current.size or sha.hexdigest() != current.digest:
        raise ValueError("Public JAR does not match the selected release")


def copy_static(source, target):
    Path(target).write_bytes(asset_bytes(Path(source)))
    return target


def build(current, older):
    html = render(current, older, os.getenv("GOOGLE_SITE_VERIFICATION", ""))
    sitemap = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
               f'  <url><loc>{URL}</loc></url>\n</urlset>\n')
    OUTPUT.mkdir(exist_ok=True)
    for name in ("evolution-2-ua-banner.webp", "social-preview.jpg"):
        shutil.copyfile(ASSETS / name, OUTPUT / name)
    for name in ("site.css", "gallery.js"):
        copy_static(ROOT / name, OUTPUT / name)
    shutil.copytree(ROOT / "assets", OUTPUT / "assets", dirs_exist_ok=True, copy_function=copy_static)
    for name, content in (("index.html", html), ("sitemap.xml", sitemap)):
        (OUTPUT / name).write_text(content, encoding="utf-8", newline="\n")
    fingerprint = hashlib.sha256()
    for file in sorted(OUTPUT.rglob("*")):
        if file.is_file() and file.name != "build-id.txt":
            fingerprint.update(file.relative_to(OUTPUT).as_posix().encode())
            fingerprint.update(hashlib.sha256(file.read_bytes()).digest())
    (OUTPUT / "build-id.txt").write_text(fingerprint.hexdigest() + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-download", action="store_true", help="Check public JAR size and digest")
    args = parser.parse_args()
    active, previous = select(*fetch())
    if args.verify_download:
        verify_download(active)
    build(active, previous)
    print(f"Evolution 2 UA {active.version} / FTB Evolution 2 {active.pack} / "
          f"{active.size} bytes / {active.digest} / {len(previous)} older releases")
