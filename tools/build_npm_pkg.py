#!/usr/bin/env python3
"""Stage a self-contained npm package for RockShiny Studio into dist-npm/.

Uses rockshiny_studio's canonical catalog builders (write_song_catalog,
write_catalog, write_riff_catalog) to assemble:
  - index.html and inst/studio/ browser assets
  - npm/ runtime files (package.json, index.js, index.d.ts, bin/, README.md)
  - .npmrc and LICENSE MIT (no keys or passwords anywhere in the file)
  - studio/songs/ containing ONLY the songs listed in npm/open-songs.json
  - studio/presets/ containing all standard families + only matching from-songs
    presets and referenced samples
  - studio/riffs/ rebuilt from standard riffs + extra.json + only included songs

Leaves the repository's full studio/ directory untouched.
"""
import argparse
import json
import os
import shutil
import stat
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from rockshiny_studio.build import song_info, write_catalog, write_song_catalog  # noqa: E402
from rockshiny_studio.riffs import write_riff_catalog  # noqa: E402

RAW_AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}


def _ignore_junk(_src, names):
    return [n for n in names if n == ".DS_Store" or n == "__pycache__"]


def _ignore_song_dir(_src, names):
    ignored = []
    for n in names:
        if n == ".DS_Store" or os.path.splitext(n)[1].lower() in RAW_AUDIO_EXTS:
            ignored.append(n)
    return ignored


def _dir_size_bytes(path):
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for fn in filenames:
            fp = os.path.join(dirpath, fn)
            if os.path.isfile(fp):
                total += os.path.getsize(fp)
    return total


def stage_npm_package(out_dir=None, manifest_path=None, version_override=None, keep_all_presets=False):
    out_dir = os.path.abspath(out_dir or os.path.join(ROOT, "dist-npm"))
    manifest_path = os.path.abspath(manifest_path or os.path.join(ROOT, "npm", "open-songs.json"))

    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    open_ids = list(manifest["songs"])
    open_id_set = set(open_ids)
    if not open_ids:
        raise ValueError(f"No songs listed in {manifest_path}")

    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir, exist_ok=True)

    # 1. Core web assets and package files
    shutil.copy2(os.path.join(ROOT, "index.html"), os.path.join(out_dir, "index.html"))
    pt_html = os.path.join(ROOT, "pt.html")
    if os.path.isfile(pt_html):
        shutil.copy2(pt_html, os.path.join(out_dir, "pt.html"))
    shutil.copy2(os.path.join(ROOT, "LICENSE"), os.path.join(out_dir, "LICENSE"))
    shutil.copy2(os.path.join(ROOT, ".npmrc"), os.path.join(out_dir, ".npmrc")) #no password or keys in this file
    shutil.copytree(
        os.path.join(ROOT, "inst", "studio"),
        os.path.join(out_dir, "inst", "studio"),
        ignore=_ignore_junk,
    )

    npm_src = os.path.join(ROOT, "npm")
    for fn in ("package.json", "index.js", "index.d.ts", "README.md"):
        shutil.copy2(os.path.join(npm_src, fn), os.path.join(out_dir, fn))
    if version_override:
        pkg_path = os.path.join(out_dir, "package.json")
        with open(pkg_path, encoding="utf-8") as f:
            pkg_data = json.load(f)
        pkg_data["version"] = version_override
        with open(pkg_path, "w", encoding="utf-8") as f:
            json.dump(pkg_data, f, indent=2, ensure_ascii=False)
            f.write("\n")
    shutil.copytree(
        os.path.join(npm_src, "bin"),
        os.path.join(out_dir, "bin"),
        ignore=_ignore_junk,
    )
    cli_path = os.path.join(out_dir, "bin", "rockshiny-studio.js")
    os.chmod(cli_path, os.stat(cli_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    # 2. Songs: copy only open_songs pre-split folders & rebuild songs catalog
    src_songs_dir = os.path.join(ROOT, "studio", "songs")
    dist_studio_dir = os.path.join(out_dir, "studio")
    dist_songs_dir = os.path.join(dist_studio_dir, "songs")
    os.makedirs(dist_songs_dir, exist_ok=True)

    with open(os.path.join(src_songs_dir, "songs.json"), encoding="utf-8") as f:
        full_songs_meta = json.load(f)

    songs_by_id = {s["id"]: s for s in full_songs_meta.get("songs", [])}
    missing = [sid for sid in open_ids if sid not in songs_by_id]
    if missing:
        raise KeyError(f"Songs in manifest missing from studio/songs/songs.json: {missing}")

    kept_songs_meta = [songs_by_id[sid] for sid in open_ids]
    kept_files = {s.get("file") for s in kept_songs_meta if s.get("file")}
    kept_titles = {s.get("title") for s in kept_songs_meta if s.get("title")}

    allowed_from_song_presets = set()
    for sid in open_ids:
        src_song_folder = os.path.join(src_songs_dir, sid)
        if not os.path.isdir(src_song_folder):
            raise FileNotFoundError(f"Missing pre-split song directory: {src_song_folder}")
        dst_song_folder = os.path.join(dist_songs_dir, sid)
        shutil.copytree(src_song_folder, dst_song_folder, ignore=_ignore_song_dir)

        analysis_json = os.path.join(dst_song_folder, "analysis.json")
        if os.path.exists(analysis_json):
            with open(analysis_json, encoding="utf-8") as f:
                analysis = json.load(f)
            for lane in analysis.get("lanes", []):
                if lane.get("preset"):
                    allowed_from_song_presets.add(lane["preset"])

    filtered_songs_json = {
        "format": full_songs_meta.get("format", "rockshiny-songs/1"),
        "note": "Open songs bundled in the @tuliobaars/rockshiny-studio npm package.",
        "songs": kept_songs_meta,
    }
    with open(os.path.join(dist_songs_dir, "songs.json"), "w", encoding="utf-8") as f:
        json.dump(filtered_songs_json, f, indent=2, ensure_ascii=False)
        f.write("\n")

    song_entries = write_song_catalog(
        song_info(dist_songs_dir),
        dist_songs_dir,
        dist_songs_dir,
        rel_base="studio/songs/",
    )

    # 3. Presets: copy all standard families + matching from-songs + referenced samples
    src_presets_dir = os.path.join(ROOT, "studio", "presets")
    dist_presets_dir = os.path.join(dist_studio_dir, "presets")
    dist_samples_dir = os.path.join(dist_presets_dir, "samples")
    os.makedirs(dist_samples_dir, exist_ok=True)

    referenced_samples = set()
    kept_from_songs = 0
    dropped_from_songs = 0

    for entry in sorted(os.listdir(src_presets_dir)):
        src_entry = os.path.join(src_presets_dir, entry)
        if not os.path.isdir(src_entry) or entry == "samples":
            continue

        dst_fam_dir = os.path.join(dist_presets_dir, entry)
        os.makedirs(dst_fam_dir, exist_ok=True)

        for fn in sorted(os.listdir(src_entry)):
            if not fn.endswith(".json"):
                continue
            src_preset = os.path.join(src_entry, fn)
            with open(src_preset, encoding="utf-8") as f:
                preset = json.load(f)

            if entry == "from-songs" and not keep_all_presets:
                src_meta = preset.get("source") or {}
                pid = preset.get("id")
                keep = (
                    pid in allowed_from_song_presets
                    or src_meta.get("file") in kept_files
                    or src_meta.get("song") in kept_titles
                )
                if not keep:
                    dropped_from_songs += 1
                    continue
                kept_from_songs += 1
            elif entry == "from-songs":
                kept_from_songs += 1

            shutil.copy2(src_preset, os.path.join(dst_fam_dir, fn))
            sample_rel = (preset.get("sampler") or {}).get("samples")
            if sample_rel:
                referenced_samples.add(sample_rel)

    for sample_rel in sorted(referenced_samples):
        src_sample = os.path.join(src_presets_dir, sample_rel)
        if not os.path.isfile(src_sample):
            raise FileNotFoundError(f"Referenced preset sample missing: {src_sample}")
        dst_sample = os.path.join(dist_presets_dir, sample_rel)
        os.makedirs(os.path.dirname(dst_sample), exist_ok=True)
        shutil.copy2(src_sample, dst_sample)

    presets = write_catalog(dist_presets_dir, name="RockShiny Studio", rel_base="studio/presets/")

    # 4. Riffs: copy extra.json and rebuild studio/riffs/catalog.js for included songs only
    src_riffs_dir = os.path.join(ROOT, "studio", "riffs")
    dist_riffs_dir = os.path.join(dist_studio_dir, "riffs")
    os.makedirs(dist_riffs_dir, exist_ok=True)
    extra_riffs = os.path.join(src_riffs_dir, "extra.json")
    if os.path.isfile(extra_riffs):
        shutil.copy2(extra_riffs, os.path.join(dist_riffs_dir, "extra.json"))
    riffs = write_riff_catalog(dist_studio_dir, dist_songs_dir)

    # 5. Integrity verification
    if len(song_entries) != len(open_ids):
        raise RuntimeError(f"Expected {len(open_ids)} songs in catalog, got {len(song_entries)}")
    for entry in song_entries:
        if entry["id"] not in open_id_set:
            raise RuntimeError(f"Unexpected song in catalog: {entry['id']}")
        for key in ("script", "analysis"):
            rel = entry.get(key)
            if not rel or not os.path.isfile(os.path.join(out_dir, rel)):
                raise FileNotFoundError(f"Song {entry['id']} missing {key}: {rel}")

    for preset in presets:
        sample_rel = (preset.get("sampler") or {}).get("samples")
        if sample_rel and not os.path.isfile(os.path.join(out_dir, sample_rel)):
            raise FileNotFoundError(f"Preset {preset['id']} missing sample: {sample_rel}")

    size_mb = _dir_size_bytes(out_dir) / (1024 * 1024)
    print(f"Staged npm package -> {out_dir}")
    print(f"  songs:   {len(song_entries)} ({', '.join(s['id'] for s in song_entries)})")
    print(f"  presets: {len(presets)} (from-songs kept={kept_from_songs}, dropped={dropped_from_songs})")
    print(f"  samples: {len(referenced_samples)} files")
    print(f"  riffs:   {len(riffs)}")
    print(f"  size:    {size_mb:.1f} MiB uncompressed")
    return {
        "out_dir": out_dir,
        "songs": len(song_entries),
        "presets": len(presets),
        "samples": len(referenced_samples),
        "riffs": len(riffs),
        "size_mb": round(size_mb, 2),
    }


def main():
    parser = argparse.ArgumentParser(description="Stage the RockShiny Studio npm package into dist-npm/.")
    parser.add_argument("--out", default=os.path.join(ROOT, "dist-npm"), help="Output directory (default: dist-npm)")
    parser.add_argument(
        "--manifest",
        default=os.path.join(ROOT, "npm", "open-songs.json"),
        help="Path to open-songs manifest JSON",
    )
    parser.add_argument(
        "--version",
        default=None,
        help="Override package.json version in the staged dist-npm output",
    )
    parser.add_argument(
        "--keep-all-presets",
        action="store_true",
        help="Preserve all from-songs presets even for songs excluded from the manifest",
    )
    args = parser.parse_args()
    stage_npm_package(
        out_dir=args.out,
        manifest_path=args.manifest,
        version_override=args.version,
        keep_all_presets=args.keep_all_presets,
    )


if __name__ == "__main__":
    main()
