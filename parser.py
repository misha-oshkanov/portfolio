#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Misha Oshkanov — portfolio examples parser.

Scans the examples/ folder and builds the catalog the website uses:
    examples.json   (for serving over http://localhost)
    examples.js     (window.EXAMPLES_DATA — same data, so opening index.html
                     as a local file with file:// also works)
It also mirrors config.json into config.js for the same reason.

Expected layout (recommended):

    examples/
      <category>/                    <- id from config.json, e.g. mastering
        <subcategory>/               <- id from config.json, e.g. pop
          Artist - Song Title/
            audio.mp3                <- any name works, audio.* is preferred
            cover.jpg                <- optional; fallback: embedded MP3 cover

Also supported: shallower layouts (examples/<category>/<folder>/,
examples/<folder>/, audio file directly in a category/subcategory folder)
and an optional metadata.json / info.json inside an item folder:
    {"title": "...", "artist": "...", "category": "mastering",
     "subcategory": "pop", "cover": "my-cover.jpg", "audio": "take2.mp3",
     "description": "...", "tags": ["..."]}

Title/artist resolution order:
    metadata.json  >  "Artist - Title" folder name  >  ID3 tags  >  folder/file name

Cover resolution order:
    metadata.json "cover"  >  cover.* / folder.* / artwork.* / front.* in the folder
    > any image in the folder  >  cover embedded in the audio file's ID3 tags
    (extracted once to cover_embedded.<ext> next to the audio)

Each item also gets "durationSec" when it can be computed (MP3 frame walk /
WAV header) — the player uses it as a fallback before the browser reports a
finite duration, which makes first-play scrubbing reliable.

Categories listed in config.site.hiddenCategories (currently "sfx") are excluded
from the catalog — SFX lives in the separate Sound Design block (videos), not
in the music examples grid. Folders on disk are left untouched.

Local Sound Design videos: every video file in examples/sfx/videos/ becomes a
playable card at the start of the Sound Design block (title = file name; an
image with the same file name, e.g. "My Reel.jpg" next to "My Reel.mp4", is
used as its poster). The list is written to sound-videos.js.

Hero photos: every image in assets/front-photos/ (sorted by file name) becomes
one slide of the hero crossfade slideshow — the site shows one photo at a time
behind the label, picked from hero-photos.js generated below. If the folder is
empty, the site falls back to the placeholder SVGs in assets/.

Run:  python parser.py            (or just use start-local-server.bat)
No third-party dependencies — pure standard library.
"""

import argparse
import json
import struct
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".oga", ".m4a", ".aac", ".flac", ".opus", ".aif", ".aiff"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".svg"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".m4v", ".ogv", ".ogm"}
PREFERRED_COVER_STEMS = ("cover", "folder", "artwork", "front", "cover_embedded")
SKIP_DIRS = {"__pycache__", ".git", "node_modules"}


# ----------------------------------------------------------------------------
# small helpers
# ----------------------------------------------------------------------------
def normalize_id_spacey(value):
    """Same normalisation the front-end uses, so ids always match."""
    s = str(value or "").lower().strip().replace("_", " ").replace("-", " ")
    parts = [p for p in "".join(ch if (ch.isalnum() or ch == " ") else " " for ch in s).split() if p]
    return "-".join(parts)


def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def rel_url(path):
    """Path relative to the site root, URL-quoted, posix separators."""
    rel = path.relative_to(ROOT).as_posix()
    return quote(rel, safe="/")


def log_warn(msg):
    print("  [warn] " + msg)


# ----------------------------------------------------------------------------
# minimal ID3v2 parser: TIT2 (title), TPE1 (artist), TALB (album), APIC (cover)
# ----------------------------------------------------------------------------
def _decode_text(raw):
    if not raw:
        return ""
    enc = raw[0]
    body = raw[1:]
    try:
        if enc == 0:
            text = body.decode("latin-1")
        elif enc == 1:
            text = body.decode("utf-16")
        elif enc == 2:
            text = body.decode("utf-16-be")
        else:
            text = body.decode("utf-8", errors="replace")
    except UnicodeDecodeError:
        text = body.decode("latin-1", errors="replace")
    return text.split("\x00")[0].strip()


def _find_apic_end(body, enc):
    """Return index where APIC description ends and image data begins."""
    if enc in (1, 2):
        i = 0
        while i + 1 < len(body):
            if body[i] == 0 and body[i + 1] == 0:
                return i + 2
            i += 2
        return len(body)
    idx = body.find(b"\x00")
    return len(body) if idx == -1 else idx + 1


def parse_id3(path):
    """Return {'title','artist','album','cover_bytes','cover_mime'} (any missing)."""
    info = {}
    try:
        data = path.read_bytes()
    except OSError:
        return info
    if len(data) < 10 or data[:3] != b"ID3":
        return info

    version_major = data[3]
    flags = data[5]
    size_bytes = data[6:10]
    tag_size = 0
    for b in size_bytes:
        tag_size = (tag_size << 7) | (b & 0x7F)
    pos = 10
    end = min(len(data), 10 + tag_size)

    # extended header (rare) — skip it
    if flags & 0x40:
        if version_major == 3 and pos + 4 <= end:
            ext_size = struct.unpack(">I", data[pos:pos + 4])[0]
            pos += 4 + ext_size
        elif version_major == 4 and pos + 4 <= end:
            ext = data[pos:pos + 4]
            ext_size = 0
            for b in ext:
                ext_size = (ext_size << 7) | (b & 0x7F)
            pos += ext_size

    covers = []  # (picture_type, mime, bytes)
    while pos + 10 <= end:
        frame_id_raw = data[pos:pos + 4]
        try:
            frame_id = frame_id_raw.decode("ascii")
        except UnicodeDecodeError:
            break
        if not frame_id.strip("\x00"):
            break
        if version_major == 4:
            frame_size = 0
            for b in data[pos + 4:pos + 8]:
                frame_size = (frame_size << 7) | (b & 0x7F)
        else:
            frame_size = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        body_start = pos + 10
        body_end = min(end, body_start + frame_size)
        body = data[body_start:body_end]

        if frame_id in ("TIT2", "TPE1", "TALB") and body:
            key = {"TIT2": "title", "TPE1": "artist", "TALB": "album"}[frame_id]
            text = _decode_text(body)
            if text and key not in info:
                info[key] = text
        elif frame_id == "APIC" and body:
            enc = body[0]
            rest = body[1:]
            nul = rest.find(b"\x00")
            if nul != -1:
                mime = rest[:nul].decode("latin-1", errors="replace").strip()
                rest2 = rest[nul + 1:]
                if len(rest2) >= 1:
                    pic_type = rest2[0]
                    img_start = _find_apic_end(rest2[1:], enc)
                    img = rest2[1 + img_start:]
                    if img:
                        covers.append((pic_type, mime, img))

        if frame_size <= 0:
            break
        pos = body_start + frame_size

    if covers:
        # prefer front cover (type 3), else first picture
        covers.sort(key=lambda c: 0 if c[0] == 3 else 1)
        _, mime, img = covers[0]
        info["cover_bytes"] = img
        info["cover_mime"] = mime
    return info


MIME_TO_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/avif": ".avif",
    "image/svg+xml": ".svg",
}


# ----------------------------------------------------------------------------
# duration estimation (fallback for browsers that report Infinity/NaN duration
# for streamed MP3s in the first moments — the player uses durationSec then)
# ----------------------------------------------------------------------------
_MP3_BITRATES_MPEG1 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]
_MP3_BITRATES_MPEG2 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0]
_MP3_SAMPLE_RATES = {
    3: [44100, 48000, 32000],   # MPEG-1
    2: [22050, 24000, 16000],   # MPEG-2
    0: [11025, 12000, 8000],    # MPEG-2.5
}


def _mp3_duration_sec(path):
    try:
        data = path.read_bytes()
    except OSError:
        return None
    pos = 0
    if len(data) >= 10 and data[:3] == b"ID3":
        size = 0
        for b in data[6:10]:
            size = (size << 7) | (b & 0x7F)
        pos = 10 + size + (10 if data[5] & 0x10 else 0)  # + ID3v2 footer if present
    total_samples = 0
    sample_rate = None
    frames = 0
    while pos + 4 <= len(data):
        if data[pos] != 0xFF or (data[pos + 1] & 0xE0) != 0xE0:
            nxt = data.find(b"\xff", pos + 1)
            if nxt == -1:
                break
            pos = nxt
            continue
        header = int.from_bytes(data[pos:pos + 4], "big")
        version = (header >> 19) & 0x3          # 3=MPEG1, 2=MPEG2, 0=MPEG2.5
        layer = (header >> 17) & 0x3
        bitrate_idx = (header >> 12) & 0xF
        sr_idx = (header >> 10) & 0x3
        padding = (header >> 9) & 0x1
        if version == 1 or layer != 1 or bitrate_idx in (0, 15) or sr_idx == 3:
            pos += 1
            continue
        bitrate = (_MP3_BITRATES_MPEG1 if version == 3 else _MP3_BITRATES_MPEG2)[bitrate_idx]
        sr = _MP3_SAMPLE_RATES[version][sr_idx]
        if version == 3:
            frame_len = (144 * bitrate * 1000) // sr + padding
            samples = 1152
        else:
            frame_len = (72 * bitrate * 1000) // sr + padding
            samples = 576
        if frame_len < 4:
            pos += 1
            continue
        if sample_rate is None:
            sample_rate = sr
        total_samples += samples
        frames += 1
        pos += frame_len
    if frames == 0 or not sample_rate:
        return None
    return round(total_samples / sample_rate, 3)


def _wav_duration_sec(path):
    import wave as wavemod
    try:
        with wavemod.open(str(path), "rb") as wf:
            frames, rate = wf.getnframes(), wf.getframerate()
    except Exception:  # noqa: BLE001 - not a plain WAV, caller just gets no duration
        return None
    return round(frames / rate, 3) if rate else None


def audio_duration_sec(path):
    ext = path.suffix.lower()
    dur = None
    if ext == ".mp3":
        dur = _mp3_duration_sec(path)
    elif ext == ".wav":
        dur = _wav_duration_sec(path)
    return dur if (dur and dur > 0) else None


# ----------------------------------------------------------------------------
# discovery
# ----------------------------------------------------------------------------
def find_audio_file(folder, meta):
    files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS]
    if not files:
        return None
    wanted = (meta or {}).get("audio")
    if wanted:
        for p in files:
            if p.name.lower() == str(wanted).lower():
                return p
        log_warn("metadata audio '%s' not found in %s — using first audio file" % (wanted, folder))
    files.sort(key=lambda p: (0 if p.stem.lower() == "audio" else 1, p.name.lower()))
    return files[0]


def find_cover_file(folder, meta):
    images = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    if not images:
        return None
    wanted = (meta or {}).get("cover")
    if wanted:
        for p in images:
            if p.name.lower() == str(wanted).lower():
                return p
        log_warn("metadata cover '%s' not found in %s — falling back" % (wanted, folder))
    for stem in PREFERRED_COVER_STEMS:
        matches = [p for p in images if p.stem.lower() == stem]
        if matches:
            matches.sort(key=lambda p: p.name.lower())
            return matches[0]
    images.sort(key=lambda p: p.name.lower())
    return images[0]


def load_meta(folder):
    for name in ("metadata.json", "info.json"):
        p = folder / name
        if p.is_file():
            try:
                data = load_json(p)
                return data if isinstance(data, dict) else {}
            except Exception as exc:  # noqa: BLE001 - report and continue
                log_warn("cannot parse %s (%s) — ignoring it" % (p, exc))
    return {}


def split_folder_title(folder_name):
    if " - " in folder_name:
        artist, title = folder_name.split(" - ", 1)
        artist, title = artist.strip(), title.strip()
        if artist and title:
            return artist, title
    return "", folder_name.strip()


def scan(examples_dir):
    """Return list of example dicts (unsorted)."""
    items = []
    if not examples_dir.is_dir():
        log_warn("examples/ folder not found: %s" % examples_dir)
        return items

    # every directory that directly contains at least one audio file is an item
    dirs_with_audio = []
    import os
    for dirpath, dirnames, filenames in os.walk(examples_dir):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        if any(Path(f).suffix.lower() in AUDIO_EXTS for f in filenames):
            dirs_with_audio.append(Path(dirpath))

    for folder in sorted(dirs_with_audio, key=lambda p: str(p).lower()):
        meta = load_meta(folder)
        audio_path = find_audio_file(folder, meta)
        if audio_path is None:
            continue

        rel_parts = folder.relative_to(examples_dir).parts
        if len(rel_parts) >= 3:
            category = normalize_id_spacey(rel_parts[0])
            subcategory = normalize_id_spacey(rel_parts[1])
            folder_name = rel_parts[-1]
        elif len(rel_parts) == 2:
            category = normalize_id_spacey(rel_parts[0])
            subcategory = ""
            folder_name = rel_parts[1]
        elif len(rel_parts) == 1:
            category, subcategory = "", ""
            folder_name = rel_parts[0]
        else:  # audio directly inside examples/
            category, subcategory = "", ""
            folder_name = audio_path.stem

        if meta.get("category"):
            category = normalize_id_spacey(meta["category"])
        if meta.get("subcategory"):
            subcategory = normalize_id_spacey(meta["subcategory"])

        tags = parse_id3(audio_path) if audio_path.suffix.lower() == ".mp3" else {}

        artist, title = split_folder_title(folder_name)
        if not artist:
            artist = tags.get("artist", "")
        if (not title or title == folder_name) and " - " not in folder_name and tags.get("title"):
            title = tags["title"]
        if meta.get("artist"):
            artist = str(meta["artist"]).strip()
        if meta.get("title"):
            title = str(meta["title"]).strip()
        if not title:
            title = audio_path.stem

        cover_path = find_cover_file(folder, meta)
        cover_source = "file" if cover_path else ""
        if cover_path is None and tags.get("cover_bytes"):
            ext = MIME_TO_EXT.get((tags.get("cover_mime") or "").lower(), ".jpg")
            existing = folder / ("cover_embedded" + ext)
            if not existing.is_file() or existing.read_bytes() != tags["cover_bytes"]:
                existing.write_bytes(tags["cover_bytes"])
                print("  [cover] extracted embedded cover -> %s" % existing.relative_to(ROOT))
            cover_path = existing
            cover_source = "embedded"

        item = {
            "id": folder.relative_to(ROOT).as_posix(),
            "title": title,
            "artist": artist,
            "category": category,
            "subcategory": subcategory,
            "audio": rel_url(audio_path),
            "cover": rel_url(cover_path) if cover_path else None,
        }
        if cover_path:
            item["coverSource"] = cover_source
        if meta.get("description"):
            item["description"] = str(meta["description"])
        if meta.get("tags"):
            item["tags"] = [str(x) for x in meta["tags"]]
        elif subcategory:
            item["tags"] = [subcategory]
        if tags.get("album"):
            item["album"] = tags["album"]
        dur = audio_duration_sec(audio_path)
        if dur:
            item["durationSec"] = dur
        items.append(item)
    return items


def sort_items(items, config):
    """Order by config category order, then subcategory order, then title."""
    cat_order = {}
    sub_order = {}
    for ci, cat in enumerate(config.get("categories", [])):
        cat_id = normalize_id_spacey(cat.get("id", ""))
        cat_order[cat_id] = ci
        for si, sub in enumerate(cat.get("subcategories", []) or []):
            sub_order[cat_id + "/" + normalize_id_spacey(sub.get("id", ""))] = si

    def key(item):
        cat = item.get("category", "")
        return (
            cat_order.get(cat, 999),
            sub_order.get(cat + "/" + item.get("subcategory", ""), 999),
            item.get("title", "").lower(),
            item.get("id", ""),
        )

    items.sort(key=key)
    return items


def check_against_config(items, config):
    known_cats = {}
    for cat in config.get("categories", []):
        subs = {normalize_id_spacey(s.get("id", "")) for s in (cat.get("subcategories") or [])}
        known_cats[normalize_id_spacey(cat.get("id", ""))] = subs
    for item in items:
        cat = item.get("category", "")
        sub = item.get("subcategory", "")
        if not cat:
            log_warn("%s: no category in path (examples/<folder>/...) — shown under 'Other'" % item["id"])
        elif cat not in known_cats:
            log_warn("%s: category '%s' is not in config.json — it will appear as an extra tab" % (item["id"], cat))
        elif sub and sub not in known_cats[cat]:
            log_warn("%s: subcategory '%s' is not in config.json for '%s' — it will appear as an extra chip" % (item["id"], sub, cat))


# ----------------------------------------------------------------------------
# output
# ----------------------------------------------------------------------------
def scan_hero_photos():
    """Image files in assets/front-photos/, sorted by name -> hero slideshow list."""
    folder = ROOT / "assets" / "front-photos"
    if not folder.is_dir():
        return []
    files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    files.sort(key=lambda p: p.name.lower())
    return [rel_url(p) for p in files]


def scan_sound_videos():
    """Video files in examples/sfx/videos/ -> Sound Design block cards."""
    folder = ROOT / "examples" / "sfx" / "videos"
    if not folder.is_dir():
        return []
    files = [p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
    files.sort(key=lambda p: str(p.relative_to(folder)).lower())
    out = []
    for path in files:
        item = {"src": rel_url(path), "title": path.stem}
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            poster = path.with_suffix(ext)
            if poster.is_file():
                item["poster"] = rel_url(poster)
                break
        out.append(item)
    return out


def write_outputs(items, config):
    examples_json = ROOT / "examples.json"
    examples_js = ROOT / "examples.js"
    config_path = ROOT / "config.json"
    config_js = ROOT / "config.js"

    examples_json.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    examples_js.write_text("window.EXAMPLES_DATA = " + json.dumps(items, ensure_ascii=False) + ";\n", encoding="utf-8")
    (ROOT / "hero-photos.js").write_text(
        "window.HERO_PHOTOS = " + json.dumps(scan_hero_photos(), ensure_ascii=False) + ";\n", encoding="utf-8")
    (ROOT / "sound-videos.js").write_text(
        "window.SOUND_VIDEOS = " + json.dumps(scan_sound_videos(), ensure_ascii=False) + ";\n", encoding="utf-8")

    if config_path.is_file():
        try:
            cfg = load_json(config_path)
            config_js.write_text("window.SITE_CONFIG = " + json.dumps(cfg, ensure_ascii=False) + ";\n", encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            log_warn("config.json is invalid (%s) — config.js not updated" % exc)
    return examples_json, examples_js


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build examples.json / examples.js from the examples/ folder.")
    parser.add_argument("--examples-dir", default=str(ROOT / "examples"), help="folder to scan (default: ./examples)")
    args = parser.parse_args(argv)

    config_path = ROOT / "config.json"
    config = {}
    if config_path.is_file():
        try:
            config = load_json(config_path)
        except Exception as exc:  # noqa: BLE001
            print("ERROR: config.json is invalid: %s" % exc)
            return 1
    else:
        log_warn("config.json not found — continuing without it")

    examples_dir = Path(args.examples_dir)
    if not examples_dir.is_absolute():
        examples_dir = (ROOT / examples_dir).resolve()

    print("Scanning %s ..." % examples_dir)
    items = scan(examples_dir)
    hidden = {normalize_id_spacey(x) for x in ((config.get("site") or {}).get("hiddenCategories") or [])}
    if hidden:
        before = len(items)
        items = [it for it in items if it.get("category") not in hidden]
        if len(items) != before:
            print("Excluded %d item(s) in hidden categories %s (see config.site.hiddenCategories)"
                  % (before - len(items), sorted(hidden)))
    items = sort_items(items, config)
    check_against_config(items, config)
    write_outputs(items, config)

    print("\nFound %d example(s):" % len(items))
    for item in items:
        cover_note = item.get("cover") or "(no cover -> placeholder)"
        print("  - [%s/%s] %s%s  |  %s  |  cover: %s" % (
            item.get("category") or "?",
            item.get("subcategory") or "?",
            (item.get("artist") + " - ") if item.get("artist") else "",
            item.get("title", ""),
            item.get("audio", ""),
            cover_note,
        ))
    print("\nHero photos in assets/front-photos/: %d" % len(scan_hero_photos()))
    print("Local videos in examples/sfx/videos/: %d" % len(scan_sound_videos()))
    print("Wrote examples.json, examples.js, hero-photos.js, sound-videos.js (and config.js mirror).")
    print("Now open the site: run start-local-server.bat, or double-click index.html.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
