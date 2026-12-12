# prepatorix-site

Static website for the Prepatorix app, served by GitHub Pages at https://prepatorix.app.

- `index.html` - landing page
- `privacy/index.html` - Privacy Policy, linked from Google Play and from the app
- `terms/index.html` - Terms of Use
- `<language>/...` - the same pages translated, for example `/ru/`, `/ru/privacy/`, `/ru/terms/`

When the app's data practices change, update `privacy/index.html` and its effective date.

Colors, fonts and the logo come from the app's design system (`core/designsystem` and
`docs/03_design/brand` in the app repository). The App Store button stays "Coming soon" until the
iOS app ships.

## Languages

The English pages at the root are the source. `tools/i18n.py` manages the translations:

```
python tools/i18n.py translate uk           # translates the missing pages of a language with Codex
python tools/i18n.py translate --all        # every missing page of every language
python tools/i18n.py translate de --force   # translates again after an English page changed
python tools/i18n.py sync                   # after any edit: switcher, hreflang, lang/dir, links
python tools/i18n.py check                  # translations keep the English markup and code
```

- The languages are the app's content languages, listed in `LANGUAGES` in the script. A language is
  linked from the switcher, listed in `hreflang` and offered to visitors only once all its pages
  exist.
- A visitor who opens `/` without a saved choice is sent to their browser language if it is
  published; a choice made in the switcher is remembered.
- Use root-absolute links (`/assets/...`, `/privacy/`): `sync` points page links to the page's
  language, and every language shares the same assets.
- Translated legal pages say that the English version prevails.
- After editing an English page, run `translate <languages> --force --pages <page>` for the changed
  page, then `sync` and `check`.
