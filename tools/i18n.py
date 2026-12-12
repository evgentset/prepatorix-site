"""Localizes the Prepatorix site.

The English pages at the root are the source. Each other language lives in its own folder
(/de/, /de/privacy/, /de/terms/) with the same markup and translated text.

    python tools/i18n.py sync                    # language switcher, hreflang, lang/dir, links
    python tools/i18n.py check                   # every translation keeps the English markup
    python tools/i18n.py translate de fr         # translates missing pages with Codex, then syncs and checks
    python tools/i18n.py translate de --force    # translates them again after the English page changed
    python tools/i18n.py translate --all         # every language whose pages are missing

Run `sync` after editing an English page and `translate` for the languages that need the change.
"""
import argparse
import html.parser
import json
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = "https://prepatorix.app"
PAGES = ["", "privacy/", "terms/"]

# Code, native name, English name, the word "Language", text direction. Matches the app's
# content languages (PD-151), in the same order.
LANGUAGES = [
    ("en", "English", "English", "Language", "ltr"),
    ("es", "Español", "Spanish", "Idioma", "ltr"),
    ("fr", "Français", "French", "Langue", "ltr"),
    ("pt", "Português", "Portuguese (Brazil)", "Idioma", "ltr"),
    ("ru", "Русский", "Russian", "Язык", "ltr"),
    ("de", "Deutsch", "German", "Sprache", "ltr"),
    ("ja", "日本語", "Japanese", "言語", "ltr"),
    ("tr", "Türkçe", "Turkish", "Dil", "ltr"),
    ("it", "Italiano", "Italian", "Lingua", "ltr"),
    ("pl", "Polski", "Polish", "Język", "ltr"),
    ("uk", "Українська", "Ukrainian", "Мова", "ltr"),
    ("nl", "Nederlands", "Dutch", "Taal", "ltr"),
    ("ro", "Română", "Romanian", "Limbă", "ltr"),
    ("el", "Ελληνικά", "Greek", "Γλώσσα", "ltr"),
    ("cs", "Čeština", "Czech", "Jazyk", "ltr"),
    ("sk", "Slovenčina", "Slovak", "Jazyk", "ltr"),
    ("sv", "Svenska", "Swedish", "Språk", "ltr"),
    ("hu", "Magyar", "Hungarian", "Nyelv", "ltr"),
    ("he", "עברית", "Hebrew", "שפה", "rtl"),
    ("id", "Bahasa Indonesia", "Indonesian", "Bahasa", "ltr"),
    ("vi", "Tiếng Việt", "Vietnamese", "Ngôn ngữ", "ltr"),
    ("ko", "한국어", "Korean", "언어", "ltr"),
    ("ar", "العربية", "Arabic", "اللغة", "rtl"),
]
CODES = [code for code, *_ in LANGUAGES]
BY_CODE = {code: (native, english, word, direction) for code, native, english, word, direction in LANGUAGES}

GLOBE = ('<svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18"><path fill="currentColor" d="M12 2a10 10 0 1 0 0 20 '
         '10 10 0 0 0 0-20zm6.93 6h-2.95a15.65 15.65 0 0 0-1.38-3.56A8.03 8.03 0 0 1 18.93 8zM12 4.04c.83 1.2 1.48 2.53 1.91 '
         '3.96h-3.82c.43-1.43 1.08-2.76 1.91-3.96zM4.26 14a8.2 8.2 0 0 1 0-4h3.38a16.5 16.5 0 0 0 0 4H4.26zm.82 2h2.95c.32 1.25.78 '
         '2.45 1.38 3.56A7.99 7.99 0 0 1 5.08 16zm2.95-8H5.08a7.99 7.99 0 0 1 4.33-3.56A15.65 15.65 0 0 0 8.03 8zM12 19.96c-.83-1.2-1.48-2.53'
         '-1.91-3.96h3.82c-.43 1.43-1.08 2.76-1.91 3.96zM14.34 14H9.66a14.7 14.7 0 0 1 0-4h4.68a14.7 14.7 0 0 1 0 4zm.25 5.56c.6-1.11 '
         '1.06-2.31 1.38-3.56h2.95a8.03 8.03 0 0 1-4.33 3.56zM16.36 14a16.5 16.5 0 0 0 0-4h3.38a8.2 8.2 0 0 1 0 4h-3.38z"/></svg>')

# Root visitors without a saved choice go to their browser language; a choice in the switcher is kept.
SCRIPT = """<script>
(function () {
  var codes = %s, key = "prepatorix-lang", alias = { "in": "id", "iw": "he", "nb": "sv" };
  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest("a[data-lang]");
    if (link) { try { localStorage.setItem(key, link.getAttribute("data-lang")); } catch (e) {} }
  });
  if (location.pathname !== "/") return;
  var go = function (code) { if (code !== "en") location.replace("/" + code + "/" + location.hash); };
  var saved = null;
  try { saved = localStorage.getItem(key); } catch (e) {}
  if (saved) { if (codes.indexOf(saved) >= 0) go(saved); return; }
  var preferred = navigator.languages || [navigator.language || ""];
  for (var i = 0; i < preferred.length; i++) {
    var code = (preferred[i] || "").toLowerCase().split("-")[0];
    code = alias[code] || code;
    if (codes.indexOf(code) >= 0) { go(code); return; }
  }
})();
</script>"""


def path_of(code: str, page: str) -> pathlib.Path:
    folder = ROOT if code == "en" else ROOT / code
    return folder / page / "index.html"


def url_of(code: str, page: str) -> str:
    return f"/{page}" if code == "en" else f"/{code}/{page}"


def region(name: str, content: str, text: str) -> str:
    pattern = re.compile(rf"<!-- {name} -->.*?<!-- /{name} -->", re.S)
    return pattern.sub(lambda _: f"<!-- {name} -->{content}<!-- /{name} -->", text)


def empty_regions(text: str, keep_legal: bool = False) -> str:
    for name in ["i18n-head", "i18n-switcher"] + ([] if keep_legal else ["i18n-legal-note"]):
        text = region(name, "", text)
    return text


def published() -> list[str]:
    """Languages with every page translated; only these are linked, listed and redirected to."""
    return [c for c in CODES if all(path_of(c, p).exists() for p in PAGES)]


def sync_page(code: str, page: str) -> None:
    live = published()
    file = path_of(code, page)
    text = file.read_text(encoding="utf-8")
    native, _, word, direction = BY_CODE[code]
    text = re.sub(r'<html[^>]*>', f'<html lang="{code}" dir="{direction}">', text, count=1)
    # Links to the site's own pages stay in the page's language; assets are shared by all languages.
    # Done before the regions are filled, so the switcher's links to other languages stay as they are.
    text = empty_regions(text, keep_legal=True)
    prefix = "" if code == "en" else f"/{code}"
    text = re.sub(r'href="(?:/[a-z]{2})?/((?:privacy/|terms/)?(?:#[^"]*)?)"', lambda m: f'href="{prefix}/{m.group(1)}"', text)
    text = re.sub(r'(src|href)="(?:\.\./)*(assets/|favicon\.svg|landing\.css|style\.css)', r'\1="/\2', text)
    # The translation note of a legal page links to the English original.
    text = re.sub(r"<!-- i18n-legal-note -->.*?<!-- /i18n-legal-note -->",
                  lambda m: re.sub(r'href="/[a-z]{2}/', 'href="/', m.group(0)), text, flags=re.S)
    head = [f'\n<link rel="canonical" href="{SITE}{url_of(code, page)}">']
    head += [f'<link rel="alternate" hreflang="{c}" href="{SITE}{url_of(c, page)}">' for c in live]
    head += [f'<link rel="alternate" hreflang="x-default" href="{SITE}{url_of("en", page)}">', SCRIPT % json.dumps(live), ""]
    text = region("i18n-head", "\n".join(head), text)
    items = "".join(
        f'<li><a href="{url_of(c, page)}" hreflang="{c}" lang="{c}" data-lang="{c}"'
        + (' aria-current="page"' if c == code else "")
        + f">{BY_CODE[c][0]}</a></li>"
        for c in live
    )
    switcher = (f'<details class="lang-switch"><summary aria-label="{word}: {native}">{GLOBE}<span>{code.upper()}</span></summary>'
                f'<ul>{items}</ul></details>')
    text = region("i18n-switcher", switcher, text)
    text = re.sub(r'(<meta property="og:url" content=")[^"]*(")', lambda m: f"{m.group(1)}{SITE}{url_of(code, page)}{m.group(2)}", text)
    file.write_text(text, encoding="utf-8")


def sync() -> None:
    for code in CODES:
        for page in PAGES:
            if path_of(code, page).exists():
                sync_page(code, page)


class Skeleton(html.parser.HTMLParser):
    """Tags and their untranslatable attributes, in order."""

    TRANSLATABLE = {"alt", "aria-label", "content", "title"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []

    def handle_starttag(self, tag, attrs):
        self.items.append((tag, tuple((k, v) for k, v in attrs if k not in self.TRANSLATABLE)))

    def handle_endtag(self, tag):
        self.items.append(("/" + tag, ()))


def skeleton(text: str) -> list:
    text = empty_regions(text)
    text = re.sub(r'<html[^>]*>', "<html>", text, count=1)
    text = re.sub(r'href="/[a-z]{2}/', 'href="/', text)
    parser = Skeleton()
    parser.feed(text)
    return parser.items


def check_page(code: str, page: str) -> list[str]:
    source, target = path_of("en", page), path_of(code, page)
    if not target.exists():
        return [f"{code}/{page}: missing"]
    english, translated = source.read_text(encoding="utf-8"), target.read_text(encoding="utf-8")
    problems = []
    a, b = skeleton(english), skeleton(translated)
    if a != b:
        first = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        problems.append(f"{code}/{page}: markup differs at tag {first}: en {a[first:first + 2]} vs {b[first:first + 2]}")
    code_blocks = lambda t: re.findall(r'<div class="code">(.*?)</div>', t, re.S)
    if code_blocks(english) != code_blocks(translated):
        problems.append(f"{code}/{page}: code blocks changed")
    if page and code != "en" and not re.search(r"<!-- i18n-legal-note --><p class=\"meta\">.+?</p><!-- /i18n-legal-note -->", translated, re.S):
        problems.append(f"{code}/{page}: translation note missing")
    if "<title>" in translated and re.search(r"<title>(.*?)</title>", translated).group(1) == re.search(r"<title>(.*?)</title>", english).group(1):
        problems.append(f"{code}/{page}: title not translated")
    return problems


def check(codes=None) -> list[str]:
    return [p for code in (codes or CODES[1:]) for page in PAGES for p in check_page(code, page)]


PROMPT = """Translate this web page of Prepatorix, an app for exam and tech-interview preparation, from English into {language}.

Rules:
- Translate the visible text and the values of the alt, aria-label, title and meta content attributes.
- Keep every tag, attribute name, class, id, href, src, entity and HTML comment exactly as it is, in the same order. Add or remove no element.
- Keep untranslated: the brand Prepatorix, everything inside <div class="code">, technology and product names (Kotlin, React, AWS, ChatGPT, Google Play, App Store ...), the language names written in their own language, e-mail addresses and URLs.
- Generic subject names (for example Machine Learning, Data Analysis, System Design, Operating Systems) may be written the way developers commonly say them in {language}.
- Write natural, concise {language} marketing and legal style, not a word-for-word calque. Use the formal or informal address that apps in {language} usually use. Format numbers and dates the {language} way.
{legal}
Reply with the complete translated HTML document only, starting with <!doctype html>, with no explanation and no code fence.

The page:

{page}"""

LEGAL = """- This is a legal page. Translate it faithfully; do not add, drop or soften any obligation.
- Between <!-- i18n-legal-note --> and <!-- /i18n-legal-note --> write exactly one paragraph, <p class="meta">...</p>, saying in {language} that this is a translation and that the English version, linked with <a href="{english_url}">, prevails if they differ.
"""


def translate_page(code: str, page: str, model: str) -> list[str]:
    _, english_name, _, _ = BY_CODE[code]
    source = empty_regions(path_of("en", page).read_text(encoding="utf-8"))
    legal = LEGAL.format(language=english_name, english_url=url_of("en", page)) if page else ""
    prompt = PROMPT.format(language=english_name, legal=legal, page=source)
    with tempfile.TemporaryDirectory() as work:
        reply = pathlib.Path(work) / "reply.txt"
        cmd = ["codex", "exec", "-m", model, "-s", "read-only", "--skip-git-repo-check",
               "-c", 'model_reasoning_effort="low"', "-o", str(reply), "-"]
        run = subprocess.run(cmd, input=prompt + "\n\nDo not use any tools, files or web search.", capture_output=True,
                             text=True, encoding="utf-8", cwd=work, timeout=1800)
        if run.returncode != 0 or not reply.exists():
            return [f"{code}/{page}: codex failed: {(run.stderr or run.stdout).strip()[-300:]}"]
        text = reply.read_text(encoding="utf-8").strip()
    text = re.sub(r"^```[a-z]*\n|\n```$", "", text)
    if not text.lower().startswith("<!doctype html>"):
        return [f"{code}/{page}: reply is not an HTML document"]
    target = path_of(code, page)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text + "\n", encoding="utf-8")
    sync_page(code, page)
    return check_page(code, page)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sync")
    sub.add_parser("check")
    tr = sub.add_parser("translate")
    tr.add_argument("languages", nargs="*")
    tr.add_argument("--all", action="store_true", help="every language with a missing page")
    tr.add_argument("--pages", nargs="*", default=PAGES, help='pages to translate: "" (landing), privacy/, terms/')
    tr.add_argument("--model", default="gpt-5.6-luna")
    tr.add_argument("--force", action="store_true", help="translate pages that already exist again")
    args = parser.parse_args()
    if args.command == "sync":
        sync()
        return 0
    if args.command == "check":
        problems = check()
        print("\n".join(problems) or "all translations match the English markup")
        return 1 if problems else 0
    sync()
    jobs = [(c, p) for c in (args.languages or CODES[1:]) for p in args.pages
            if args.force or not path_of(c, p).exists()]
    problems = []
    for code, page in jobs:
        found = translate_page(code, page, args.model)
        print(f"{code}/{page}: " + ("ok" if not found else "; ".join(found)), flush=True)
        problems += found
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
