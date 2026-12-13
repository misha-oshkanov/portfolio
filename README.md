# Misha Oshkanov — portfolio website

Local static site: hero + bio + examples grid with category/subcategory tabs
and a circular play/progress control on every cover. EN/RU switch in the top bar.

## Quick start (local)

Double-click **`start-local-server.bat`** — it runs the parser, starts a local
server and opens the site in your browser (http://localhost:8000).

Or just double-click `index.html` — that also works, because the parser mirrors
the data into `config.js` / `examples.js` for `file://` use. Re-run the parser
after adding examples or editing `config.json` if you open it that way.

## Adding a new example

Create a folder and drop the audio (and cover) in — that's all:

```
examples/
  mastering/                 <- category id (from config.json)
    pop/                     <- subcategory id (from config.json)
      Artist - Song Title/
        audio.mp3            <- any audio name works; audio.* is preferred
        cover.jpg            <- optional
```

- Audio formats: mp3, wav, ogg, m4a, aac, flac, opus, aif.
- Cover formats: jpg, png, webp, gif, avif, svg.
- **No cover file?** The parser extracts the picture embedded in the MP3 tags
  (ID3 APIC) and saves it next to the audio as `cover_embedded.jpg`.
  If there is no embedded cover either, a placeholder cover is shown.
- **Title/artist** come from the folder name (`Artist - Title`), falling back
  to the MP3's ID3 title/artist tags.
- One audio per folder. For extra control (explicit title, category, cover or
  audio file name, description, tags) put a `metadata.json` in the folder:

```json
{ "title": "Song Title", "artist": "Artist", "category": "mastering",
  "subcategory": "pop", "audio": "take2.mp3", "cover": "my-cover.jpg",
  "description": "...", "tags": ["pop", "2026"] }
```

Then run `python parser.py` (or `start-local-server.bat`) to rebuild
`examples.json` / `examples.js`. Shallow layouts also work — e.g.
`examples/Artist - Title/audio.mp3` (shown under "Other" until you add
`category`/`subcategory` in `metadata.json` or move the folder).

## Categories, subcategories & colours — `config.json`

Edit categories, subcategories, their EN/RU labels and outline colours in
`config.json`. Line 1 of tabs = categories (filter, tiles slide in from the
side), line 2 = subcategories (clicking one shows only its examples and hides
the rest; click again or All to reset). Folders that use a
category/subcategory missing from `config.json` still appear — as extra
tabs/chips with a fallback colour, and the parser warns about them.

## Editing texts & photos (placeholders right now)

- **Name/bio/UI texts (EN+RU):** `app.js` → the `I18N` object (`bio_p1`…`p3`,
  hero, contact). Language is auto-detected and saved per browser.
- **Sound Design block:** placeholder video cards in `index.html` (marked `EDIT:`) —
  replace thumbnails/links with YouTube embeds or links. SFX is kept out of the
  music examples grid via `hiddenCategories` in `config.json` (parser excludes it).
  Local video files dropped into `examples/sfx/videos/` (with an optional
  same-name poster image) appear automatically as playable cards after running
  the parser. The same-name image is the preview frame — pick any moment with
  e.g. `ffmpeg -ss 8 -i "Tittle Boxing Club.mp4" -frames:v 1 -vf scale=1280:-1 -q:v 3 "Tittle Boxing Club.jpg"`, then run the parser.
- **Hero photos:** drop images into `assets/front-photos/` and re-run
  `python parser.py` — they become a one-at-a-time crossfade slideshow behind
  the hero label (sorted by file name), blended with a transparent gradient.
  If the folder is empty, placeholder SVGs in `assets/` are used instead.
- **Contact:** e-mail (`oshkanov81@gmail.com`), Telegram and Instagram links
  plus a contact form near the bottom of `index.html`. The site is static
  (no mail server), so the form's submit opens the visitor's email app with a
  pre-filled message to that address (see `initContactForm` in `app.js`).
- **Demo examples** under `examples/` are generated placeholders (short WAV
  tones + SVG covers) so the grid isn't empty — delete those folders any time
  and drop in real work instead.

## Files

| File | Purpose |
|---|---|
| `index.html` | page structure |
| `style.css` | styling (soft mid-tone palette) |
| `app.js` | language switch, tabs, grid, player with seek ring |
| `config.json` | categories / subcategories / colours (you edit this) |
| `parser.py` | scans `examples/` + `assets/front-photos/`, builds catalogs (+ ID3 cover extraction) |
| `examples.json` / `examples.js` | generated catalog — don't edit by hand |
| `hero-photos.js` | generated hero slideshow photo list — don't edit by hand |
| `sound-videos.js` | generated local-video list for Sound Design — don't edit by hand |
| `config.js` | generated mirror of `config.json` for `file://` use |
| `server.py` | local server WITH HTTP Range support (instant first-time scrubbing; `python -m http.server` lacks it) |
| `start-local-server.bat` | parser + local server + open browser |
| `assets/front-photos/` | hero slideshow photos (you drop them here) |
| `assets/` | fallback placeholder heroes, placeholder cover |

## Publishing later

It's a plain static site — upload the whole folder to any static host
(Netlify, Vercel, GitHub Pages…). Re-run `python parser.py` after adding
examples and redeploy. No build step, no dependencies.
