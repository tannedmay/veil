#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# Reading Arc's sidebar (parseArcSidebar, arcSpaceTheme, arcColor) and Zen's session, folder and space formats follows
# Zen Browser's source (https://github.com/zen-browser/desktop, src/zen/migration and src/zen/sessionstore, MPL-2.0).
"""
arc_zen.py (veil arc discover | check | extensions | tabs | settings) - after Zen's own Arc import ("Spaces and pinned
tabs"): check that Zen matches Arc, list extensions to install again, open Arc's unpinned tabs in the right Zen space,
and give Zen Arc's shortcuts where they differ. Formats are Zen's own (Zen 1.25.1b source, noted where used).

  discover     the SHAPE of Arc's sidebar and Zen's profile: names, types, counts, never values
  check        each Arc Space vs its Zen space: pinned tabs, folders, icon; Favorites vs Essentials. Read-only
  extensions   Arc extensions vs Zen add-ons; an addons.mozilla.org search link for each missing one. Read-only
  tabs         Arc's unpinned (Today) tabs, opened by Zen into the space in front, space by space (asks first)
  settings     Arc's default keys and Ctrl+Tab order where Zen's differ: dry run, approve, backup + undo.sh, verify
Env: ARC_SIDEBAR, ARC_DIR, ZEN_DIR, VEIL_HOME. Offline: no network calls.
"""
import argparse
import configparser
import glob
import json
import os
import re
import shutil
import sqlite3
import struct
import sys
import tempfile

ARC_FILE = os.environ.get("ARC_SIDEBAR", "~/Library/Application Support/Arc/StorableSidebar.json")
ZEN_DIR = os.environ.get("ZEN_DIR", "~/Library/Application Support/zen")
MAX_ITEMS = 300   # list items merged per list when reading shapes


# ---- mozlz4 (Firefox's .jsonlz4): "mozLz40\0" + uint32 size + one LZ4 block. Pure Python, no lz4 module needed.
def lz4_block_decompress(src):
    dst, i, n = bytearray(), 0, len(src)
    while i < n:
        token = src[i]; i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = src[i]; i += 1; lit += b
                if b != 255:
                    break
        dst += src[i:i + lit]; i += lit
        if i >= n:
            break
        off = src[i] | (src[i + 1] << 8); i += 2
        ml = token & 15
        if ml == 15:
            while True:
                b = src[i]; i += 1; ml += b
                if b != 255:
                    break
        ml += 4
        start = len(dst) - off
        if off >= ml:
            dst += dst[start:start + ml]
        else:
            for k in range(ml):
                dst.append(dst[start + k])
    return bytes(dst)


def lz4_block_literals(data):
    """A valid LZ4 block holding only literals (Firefox reads it; used when writing)."""
    n = len(data)
    if n < 15:
        return bytes([n << 4]) + data
    out, rest = bytearray([0xF0]), n - 15
    while rest >= 255:
        out.append(255); rest -= 255
    out.append(rest)
    return bytes(out) + data


def read_mozlz4(path):
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:8] != b"mozLz40\0":
        raise ValueError("not a mozlz4 file")
    size = struct.unpack("<I", raw[8:12])[0]
    out = lz4_block_decompress(raw[12:])
    if len(out) != size:
        raise ValueError(f"size {len(out)} != header {size}")
    return json.loads(out.decode("utf-8"))


def replace_text(path, text):
    """Write text to path through a temporary file, keeping path's permissions (0600 for a new file). The temporary
    file is created 0600, so it is never readable by others, even for a moment."""
    try:
        mode = os.stat(path).st_mode & 0o7777
    except FileNotFoundError:
        mode = 0o600
    tmp = path + ".veil-tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def write_mozlz4(path, obj):
    data = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    with open(path, "wb") as f:
        f.write(b"mozLz40\0" + struct.pack("<I", len(data)) + lz4_block_literals(data))


# ---- shapes: key paths and value types, never values
IDLIKE = re.compile(r"^(\{?[0-9a-fA-F-]{8,}\}?|\d+|.*[/:@ ].*|.{41,})$")


def tname(v):
    return {dict: "object", list: "list", str: "text", bool: "bool", int: "number", float: "number",
            type(None): "null"}.get(type(v), type(v).__name__)


def shape(v, path, acc, depth=0, maxdepth=9):
    acc.setdefault(path, set()).add(tname(v))
    if depth >= maxdepth:
        return
    if isinstance(v, dict):
        for k, x in v.items():
            key = "<key>" if IDLIKE.match(str(k)) else str(k)
            shape(x, f"{path}.{key}", acc, depth + 1, maxdepth)
    elif isinstance(v, list):
        for x in v[:MAX_ITEMS]:
            shape(x, f"{path}[]", acc, depth + 1, maxdepth)


def print_shape(acc, keep=None, indent="    "):
    for p in sorted(acc):
        if keep and not keep(p):
            continue
        print(f"{indent}{p}: {'|'.join(sorted(acc[p]))}")


def pairs(seq):
    out = {}
    if isinstance(seq, list):
        for i in range(len(seq) - 1):
            if isinstance(seq[i], str) and isinstance(seq[i + 1], dict):
                out[seq[i]] = seq[i + 1]
        for o in seq:
            if isinstance(o, dict) and isinstance(o.get("id"), str):
                out.setdefault(o["id"], o)
    return out


# ---- Arc
def discover_arc(path):
    print("== Arc")
    if not os.path.exists(path):
        print("  no StorableSidebar.json (Arc not used on this Mac, or another path: --arc-file)")
        return
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    print(f"  file: StorableSidebar.json, {os.path.getsize(path)} bytes")
    print("  top level: " + ", ".join(sorted(map(str, data.keys()))))
    conts = data.get("sidebar", {}).get("containers", [])
    print(f"  sidebar.containers: {len(conts)}")
    for i, c in enumerate(conts):
        if isinstance(c, dict):
            print(f"    [{i}] keys: " + ", ".join(sorted(c.keys())))
    main = next((c for c in conts if isinstance(c, dict) and "spaces" in c and "items" in c), None)
    if not main:
        print("  no container with spaces + items")
        return
    spaces, items = pairs(main["spaces"]), pairs(main["items"])
    tabs = sum(1 for it in items.values() if ((it.get("data") or {}).get("tab") or {}).get("savedURL"))
    print(f"  spaces: {len(spaces)}   items: {len(items)} ({tabs} tabs, {len(items) - tabs} folders/containers)")
    acc = {}
    for s in spaces.values():
        shape(s, "space", acc)
    print("  space fields (merged over all Spaces):")
    print_shape(acc)
    acc = {}
    for it in list(items.values())[:2000]:
        shape(it, "item", acc)
    print("  item fields (merged):")
    print_shape(acc)
    for k in ("topAppsContainerIDs",):
        v = main.get(k)
        print(f"  {k}: {tname(v)} of {len(v) if isinstance(v, list) else 0}")


# ---- Zen
def zen_profiles(zdir):
    ini = os.path.join(zdir, "profiles.ini")
    if not os.path.exists(ini):
        return []
    cp = configparser.RawConfigParser()
    cp.read(ini, encoding="utf-8")
    installs = {cp.get(s, "Default") for s in cp.sections() if s.startswith("Install") and cp.has_option(s, "Default")}
    out = []
    for s in cp.sections():
        if not s.startswith("Profile") or not cp.has_option(s, "Path"):
            continue
        rel = cp.get(s, "Path")
        p = os.path.join(zdir, rel) if cp.get(s, "IsRelative", fallback="1") == "1" else rel
        out.append((p, rel in installs or cp.get(s, "Default", fallback="0") == "1"))
    return out


def sqlite_copy(src, tmp):
    dst = os.path.join(tmp, os.path.basename(src))
    for ext in ("", "-wal", "-shm"):
        if os.path.exists(src + ext):
            shutil.copy2(src + ext, dst + ext)
    return sqlite3.connect(f"file:{dst}?mode=ro", uri=True)


def discover_profile(p, tmp):
    print(f"  profile: {os.path.basename(p)}")
    ci = os.path.join(p, "compatibility.ini")
    if os.path.exists(ci):
        for line in open(ci, encoding="utf-8", errors="replace"):
            if line.startswith("LastVersion="):
                print(f"    Zen/Firefox version: {line.split('=', 1)[1].strip()}")
    names = sorted(os.listdir(p))
    rel = [n for n in names if re.search(r"zen|session|places\.sqlite$|containers\.json$", n, re.I)]
    print("    files: " + ", ".join(f"{n} ({os.path.getsize(os.path.join(p, n))}b)" if os.path.isfile(os.path.join(p, n))
                                   else n + "/" for n in rel))
    if os.path.isdir(os.path.join(p, "sessionstore-backups")):
        print("    sessionstore-backups/: " + ", ".join(sorted(os.listdir(os.path.join(p, "sessionstore-backups")))))
    pl = os.path.join(p, "places.sqlite")
    if os.path.exists(pl):
        try:
            db = sqlite_copy(pl, tmp)
            t = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'zen%' ORDER BY name")]
            print("    places.sqlite zen tables: " + (", ".join(t) or "none"))
            for name in t:
                cols = [f"{r[1]} {r[2]}" for r in db.execute(f'PRAGMA table_info("{name}")')]
                n = db.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                print(f"      {name} ({n} rows): " + ", ".join(cols))
            db.close()
        except Exception as e:  # noqa: BLE001
            print(f"    places.sqlite: can't read ({type(e).__name__}: {e})")
    for f in sorted(glob.glob(os.path.join(p, "zen*.json*")) + glob.glob(os.path.join(p, "zen*", "*.json*"))):
        relname = os.path.relpath(f, p)
        try:
            data = read_mozlz4(f) if f.endswith("lz4") else json.load(open(f, encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"    {relname}: can't read ({type(e).__name__})")
            continue
        acc = {}
        shape(data, "$", acc)
        print(f"    {relname} shape:")
        print_shape(acc, indent="      ")
        if isinstance(data, dict):
            for k, v in data.items():
                if isinstance(v, list):
                    print(f"      count {k}: {len(v)}")
    for f in ("sessionstore.jsonlz4", "sessionstore-backups/recovery.jsonlz4"):
        fp = os.path.join(p, f)
        if not os.path.exists(fp):
            continue
        try:
            data = read_mozlz4(fp)
        except Exception as e:  # noqa: BLE001
            print(f"    {f}: can't read ({type(e).__name__})")
            continue
        acc = {}
        shape(data, "$", acc, maxdepth=7)
        zen = lambda q: (re.search(r"zen|pinned|essential|workspace|folder|group|space", q, re.I)
                         or q.count(".") + q.count("[]") <= 3 or re.fullmatch(r"\$\.windows\[\]\.tabs\[\]\.[^.\[]+", q))
        print(f"    {f} shape (Zen-related and top-level paths):")
        print_shape(acc, keep=zen, indent="      ")
        break
    pj = os.path.join(p, "prefs.js")
    if os.path.exists(pj):
        rx = re.compile(r'user_pref\("(zen\.[^"]*(?:workspace|pinned|essential|session|folder|space|tabs)[^"]*)",\s*(.*?)\);', re.I)
        rows = []
        for line in open(pj, encoding="utf-8", errors="replace"):
            m = rx.search(line)
            if m:
                v = m.group(2).strip()
                shown = v if v in ("true", "false") or re.fullmatch(r"-?[0-9]+", v) else "<text>"
                rows.append(f"{m.group(1)} = {shown}")
        print("    prefs (zen.*: workspace/pinned/essential/session/folder/space/tabs; true/false/numbers only):")
        for r in sorted(rows):
            print(f"      {r}")


def discover_zen(zdir):
    print("== Zen")
    profs = zen_profiles(zdir)
    if not profs:
        print(f"  no profiles.ini in {zdir.replace(os.path.expanduser('~'), '~')} (--zen-dir)")
        return
    running = os.system("pgrep -xq zen 2>/dev/null || pgrep -fq 'Zen.app/Contents/MacOS' 2>/dev/null") == 0
    print(f"  profiles: {len(profs)}   Zen running: {'yes' if running else 'no'}")
    with tempfile.TemporaryDirectory() as tmp:
        for p, default in sorted(profs, key=lambda x: not x[1]):
            if not os.path.isdir(p):
                continue
            if default or len(profs) == 1:
                print("  (default)")
            discover_profile(p, tmp)



# =====================================================================================================================
# veil arc check / extensions / tabs / settings
# Formats below are Zen's own (Zen 1.25.1b source): zen-sessions.jsonlz4 in the profile holds
#   spaces[]  {uuid, name, icon, theme, containerTabId}                       (ZenSpaceManager #createWorkspaceData)
#   tabs[]    {zenWorkspace, pinned, zenEssential, groupId, entries[], index,
#              _zenPinnedInitialState.entry.url, zenStaticLabel}            (TabState patch)
#   folders[] {id, name, pinned, essential, parentId, workspaceId, splitViewGroup}   (ZenFolders storeDataForSessionStore)
# Arc is read the way Zen's own importer reads it (ZenMigrationUtils.parseArcSidebar): the "global" container,
# each Space's pinned tabs from containerIDs ("pinned"), folders = items with data.list, split views flattened.
# Shortcuts: Firefox CustomKeys, customKeys.json in the profile: {"<key id>": {modifiers, key | keycode}}, {} = cleared.
# =====================================================================================================================
import datetime as _dt
import subprocess
from urllib.parse import quote, urlsplit, urlunsplit

ARC_DIR = os.environ.get("ARC_DIR", "~/Library/Application Support/Arc")
STATE = os.path.expanduser(os.environ.get("VEIL_HOME", "~/.config/veil"))
IMPORTABLE = ("http", "https", "file", "ftp")
ARC_DEFAULT_SPACE = "thebrowser.company.defaultPersonalSpaceID"
G, Y, R, D, B, N = ("\033[32m", "\033[33m", "\033[31m", "\033[2m", "\033[1m", "\033[0m") if sys.stdout.isatty() \
    else ("",) * 6


def kv(lst):
    """Arc's [key, value, key, value...] lists, as Zen reads them."""
    return [(lst[i], lst[i + 1]) for i in range(0, len(lst) - 1, 2)] if isinstance(lst, list) else []


def norm_url(u):
    """Zen keeps http/https/file/ftp only (normalizeUrl). For comparing: host lowercase, no fragment, no trailing /."""
    if not isinstance(u, str):
        return None
    try:
        p = urlsplit(u.strip())
    except ValueError:
        return None
    if p.scheme.lower() not in IMPORTABLE:
        return None
    path = p.path.rstrip("/")
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), path, p.query, ""))


def arc_space_title(space, index):
    t = space.get("title")
    if isinstance(t, str) and t.strip():
        return t.strip()
    return "Personal" if space.get("id") == ARC_DEFAULT_SPACE else f"Space {index + 1}"


def arc_space_icon(space):
    it = (space.get("customInfo") or {}).get("iconType") or {}
    if isinstance(it.get("emoji_v2"), str) and it["emoji_v2"]:
        return it["emoji_v2"]
    if isinstance(it.get("emoji"), int):
        try:
            return chr(it["emoji"])
        except ValueError:
            return None
    return None


def arc_color(c):
    if not isinstance(c, dict):
        return None
    ch = [c.get("red"), c.get("green"), c.get("blue")]
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in ch):
        return None
    if isinstance(c.get("alpha"), (int, float)) and c["alpha"] <= 0:
        return None
    return [int(min(1, max(0, v)) * 255 + 0.5) for v in ch]


def arc_space_colors(space):
    """Up to 3 colours, first is primary (Zen: arcSpaceTheme in ZenMigrationUtils)."""
    st = ((((((((space.get("customInfo") or {}).get("windowTheme") or {}).get("background") or {}).get("single") or {})
              .get("_0") or {}).get("style") or {}).get("color") or {}).get("_0"))
    if not isinstance(st, dict):
        return []
    if st.get("blendedSingleColor"):
        cands = [((st["blendedSingleColor"] or {}).get("_0") or {}).get("color")]
    elif st.get("blendedGradient"):
        info = (st["blendedGradient"] or {}).get("_0") or {}
        cands = list(info.get("baseColors") or []) + list(info.get("overlayColors") or [])
    else:
        cands = []

        def visit(node, depth=0):
            if not isinstance(node, (dict, list)) or depth > 32:
                return
            if isinstance(node, dict) and all(k in node for k in ("red", "green", "blue")):
                cands.append(node)
                return
            for v in (node if isinstance(node, list) else node.values()):
                visit(v, depth + 1)
        visit(st)
    out = []
    for c in cands:
        col = arc_color(c)
        if col and col not in out and len(out) < 3:
            out.append(col)
    return out


def hexc(c):
    return "#%02x%02x%02x" % tuple(c)


def arc_plan(path):
    """-> {"favorites": [tab], "spaces": [{title, icon, pinned: [item], unpinned: [tab]}]};
    item = {"type": "tab", url, title} | {"type": "folder", title, items}."""
    with open(path, encoding="utf-8") as f:
        sidebar = json.load(f)
    plan = {"favorites": [], "spaces": []}
    for kind, cont in kv((sidebar.get("sidebar") or {}).get("containers")):
        if not (isinstance(kind, dict) and "global" in kind) or not isinstance(cont, dict) \
                or not isinstance(cont.get("items"), list):
            continue
        items = {it["id"]: it for _, it in kv(cont["items"]) if isinstance(it, dict) and isinstance(it.get("id"), str)}

        def children(pid):
            kids = [items[c] for c in (items.get(pid) or {}).get("childrenIds") or [] if c in items]
            return kids or [it for it in items.values() if it.get("parentID") == pid]

        def convert(pid, depth=0):
            out = []
            if depth > 32:
                return out
            for it in children(pid):
                data = it.get("data") or {}
                if data.get("tab"):
                    url = data["tab"].get("savedURL")
                    if norm_url(url):
                        out.append({"type": "tab", "url": url, "title": it.get("title") or data["tab"].get("savedTitle") or ""})
                elif "list" in data:
                    sub = convert(it["id"], depth + 1)
                    if sub:
                        out.append({"type": "folder", "title": it.get("title") or "", "items": sub})
                elif "splitView" in data:
                    out += convert(it["id"], depth + 1)
            return out

        for _, cid in kv(cont.get("topAppsContainerIDs")):
            if isinstance(cid, str):
                plan["favorites"] += flat(convert(cid))
        for _, space in kv(cont.get("spaces")):
            if not isinstance(space, dict):
                continue
            ids = dict((k, v) for k, v in kv(space.get("containerIDs")) if isinstance(k, str))
            plan["spaces"].append({
                "title": arc_space_title(space, len(plan["spaces"])),
                "icon": arc_space_icon(space),
                "colors": arc_space_colors(space),
                "pinned": convert(ids["pinned"]) if isinstance(ids.get("pinned"), str) else [],
                "unpinned": flat(convert(ids["unpinned"])) if isinstance(ids.get("unpinned"), str) else [],
            })
    return plan


def flat(items, path=()):
    out = []
    for it in items:
        if it["type"] == "tab":
            out.append({**it, "folder": "/".join(path)})
        else:
            out += flat(it["items"], path + (it["title"],))
    return out


def folders_of(items, path=()):
    out = []
    for it in items:
        if it["type"] == "folder":
            p = path + (it["title"],)
            out.append("/".join(p))
            out += folders_of(it["items"], p)
    return out


# ---- Zen
def zen_default_profile(zdir):
    profs = zen_profiles(zdir)
    for p, default in profs:
        if default and os.path.isdir(p):
            return p
    return profs[0][0] if len(profs) == 1 and os.path.isdir(profs[0][0]) else None


def zen_running():
    return subprocess.call(["pgrep", "-f", r"/Zen( Browser)?\.app/Contents/MacOS/zen"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


def zen_app():
    for d in ("/Applications", os.path.expanduser("~/Applications")):
        for name in ("Zen.app", "Zen Browser.app"):
            if os.path.isdir(os.path.join(d, name)):
                return os.path.join(d, name)
    return None


def tab_url(t):
    """A pinned tab's own URL (the one it resets to), else the page it shows."""
    u = (((t.get("_zenPinnedInitialState") or {}).get("entry")) or {}).get("url")
    if u:
        return u
    e = t.get("entries") or []
    if not e:
        return None
    i = t.get("index") or len(e)
    return e[max(0, min(len(e), i) - 1)].get("url")


def zen_state(profile):
    f = os.path.join(profile, "zen-sessions.jsonlz4")
    if not os.path.exists(f):
        return None
    data = read_mozlz4(f)
    folders = {x.get("id"): x for x in data.get("folders") or [] if isinstance(x, dict)}

    def folder_path(fid):
        parts, seen = [], set()
        while fid in folders and fid not in seen:
            seen.add(fid)
            parts.insert(0, folders[fid].get("name") or "")
            fid = folders[fid].get("parentId")
        return "/".join(parts)

    spaces = []
    for s in data.get("spaces") or []:
        uuid = s.get("uuid")
        tabs = [t for t in data.get("tabs") or [] if t.get("zenWorkspace") == uuid]
        spaces.append({
            "uuid": uuid, "name": s.get("name") or "", "icon": s.get("icon"),
            "colors": [g.get("c") for g in ((s.get("theme") or {}).get("gradientColors") or [])
                       if isinstance(g, dict) and isinstance(g.get("c"), list)],
            "pinned": [{"url": tab_url(t), "folder": folder_path(t.get("groupId"))}
                       for t in tabs if t.get("pinned") and not t.get("zenEssential")],
            "unpinned": [tab_url(t) for t in tabs if not t.get("pinned") and not t.get("zenEssential")],
            "folders": sorted({folder_path(fid) for fid, x in folders.items()
                               if x.get("workspaceId") == uuid and x.get("pinned") and not x.get("splitViewGroup")}),
        })
    essentials = [tab_url(t) for t in data.get("tabs") or [] if t.get("zenEssential")]
    return {"spaces": spaces, "essentials": essentials}


def arc_path(a):
    return os.path.expanduser(a.arc_file)


def paths(a):
    arc = os.path.expanduser(a.arc_file)
    prof = os.path.expanduser(a.profile) if a.profile else zen_default_profile(os.path.expanduser(a.zen_dir))
    if not os.path.exists(arc):
        sys.exit(f"  no Arc sidebar file at {arc.replace(os.path.expanduser('~'), '~')} (--arc-file)")
    if not prof:
        sys.exit("  no Zen profile found (--zen-dir or --profile)")
    return arc, prof


ESS_MAX_DEFAULT = 12   # zen.tabs.essentials.max (Zen prefs/zen/zen.yaml); Zen's import stops adding Essentials there


def user_pref(profile, name):
    """The value in prefs.js (any type: Firefox writes JSON literals), or None when Zen uses its default."""
    f = os.path.join(profile, "prefs.js")
    if os.path.exists(f):
        m = re.search(r'^user_pref\("' + re.escape(name) + r'",\s*(.*)\);\s*$', open(f, encoding="utf-8").read(), re.M)
        if m:
            try:
                return json.loads(m.group(1))
            except ValueError:
                return None
    return None


def ess_limit(profile):
    v = user_pref(profile, "zen.tabs.essentials.max")
    return v if isinstance(v, int) and not isinstance(v, bool) else ESS_MAX_DEFAULT


def missing_favorites(plan, zen):
    ess = {norm_url(u) for u in zen["essentials"]}
    return [t for t in plan["favorites"] if norm_url(t["url"]) not in ess]


# ---- veil arc check
def cmd_check(a):
    arc, prof = paths(a)
    plan, zen = arc_plan(arc), zen_state(prof)
    if zen is None:
        sys.exit("  Zen has no zen-sessions.jsonlz4 yet: open Zen once, then quit it")
    print(f"{B}veil · Arc → Zen: does Zen match Arc?{N}  {D}(Zen as last saved{', Zen is open: quit it for the latest' if zen_running() else ''}){N}")
    by_name = {}
    for s in zen["spaces"]:
        by_name.setdefault(s["name"].strip().lower(), []).append(s)
    problems = 0
    for sp in plan["spaces"]:
        arc_tabs = flat(sp["pinned"])
        cands = by_name.get(sp["title"].lower(), [])
        if not cands and not arc_tabs:
            print(f"  {D}ℹ️  {sp['title']}: empty in Arc (no pinned tabs), nothing to move{N}")
            continue
        if not cands:
            print(f"  {R}❌{N} {sp['title']}: no Zen space with this name ({len(arc_tabs)} pinned tabs in Arc)")
            problems += 1
            continue
        z = cands[0]
        zurls = {norm_url(t["url"]) for t in z["pinned"]}
        missing = [t for t in arc_tabs if norm_url(t["url"]) not in zurls]
        zfold = {f.lower() for f in z["folders"]}
        fmissing = [f for f in folders_of(sp["pinned"]) if f.lower() not in zfold]
        wrong_folder = []
        zf = {}
        for t in z["pinned"]:
            zf.setdefault(norm_url(t["url"]), set()).add(t["folder"].lower())
        for t in arc_tabs:
            u = norm_url(t["url"])
            if u in zf and t["folder"].lower() not in zf[u]:
                wrong_folder.append(t)
        icon_off = sp["icon"] and sp["icon"] != z["icon"]
        col_off = sp["colors"] and {hexc(c) for c in sp["colors"]} != {hexc(c) for c in z["colors"] if len(c) == 3}
        extra = len(z["pinned"]) - (len(arc_tabs) - len(missing))
        dup = f", {len(cands)} Zen spaces have this name" if len(cands) > 1 else ""
        if not (missing or fmissing or wrong_folder or icon_off or col_off):
            print(f"  {G}✅{N} {sp['title']}: {len(arc_tabs)} pinned tabs, {len(folders_of(sp['pinned']))} folders match"
                  f"{f'  {D}(+{extra} only in Zen){N}' if extra > 0 else ''}{dup}")
            continue
        problems += 1
        print(f"  {Y}⚠️ {N} {sp['title']}: {len(arc_tabs) - len(missing)}/{len(arc_tabs)} pinned tabs in Zen{dup}")
        for t in missing:
            print(f"      missing tab   {t['title'] or t['url']}  {D}{t['url']}{' in ' + t['folder'] if t['folder'] else ''}{N}")
        for f in fmissing:
            print(f"      missing folder {f}")
        for t in wrong_folder:
            print(f"      other folder  {t['title'] or t['url']}  {D}Arc: {t['folder'] or '(no folder)'}{N}")
        if icon_off:
            print(f"      icon          Arc {sp['icon']}, Zen {z['icon'] or '(none)'}")
        if col_off:
            zc = " ".join(hexc(c) for c in z["colors"] if len(c) == 3) or "(none)"
            print(f"      colours       Arc {' '.join(hexc(c) for c in sp['colors'])}, Zen {zc}"
                  f"  {D}(right-click the space > Edit theme; settings' custom colours lets you type them){N}")
    fmiss = missing_favorites(plan, zen)
    limit, total = ess_limit(prof), len(zen["essentials"])
    if fmiss:
        problems += 1
        print(f"  {Y}⚠️ {N} Favorites → Essentials: {len(plan['favorites']) - len(fmiss)}/{len(plan['favorites'])}"
              f"  {D}(Zen has {total} Essentials, limit {limit}){N}")
        for t in fmiss:
            print(f"      missing       {t['title'] or t['url']}  {D}{t['url']}{N}")
        if total + len(fmiss) > limit:
            print(f"      {D}Zen stops at {limit} Essentials (zen.tabs.essentials.max): veil arc settings can raise it to "
                  f"{total + len(fmiss)}, veil arc tabs opens the missing ones{N}")
    else:
        print(f"  {G}✅{N} Favorites → Essentials: all {len(plan['favorites'])}")
    arc_names = {s["title"].lower() for s in plan["spaces"]}
    only_zen = [s["name"] for s in zen["spaces"] if s["name"].strip().lower() not in arc_names]
    if only_zen and not any(flat(s["pinned"]) for s in plan["spaces"]):
        print(f"  {D}ℹ️  Arc's sidebar has no pinned tabs any more (signed out, reset or Spaces deleted?): nothing to compare;"
              f" Zen keeps {', '.join(only_zen)}{N}")
    elif only_zen:
        print(f"  {D}ℹ️  Zen spaces not in Arc: {', '.join(only_zen)}{N}")
    un = sum(len(s["unpinned"]) for s in plan["spaces"])
    if un:
        print(f"  {D}ℹ️  {un} unpinned (Today) tab(s) in Arc: Zen's import skips them (veil arc tabs){N}")
    print(f"\n  {'all match' if not problems else f'{problems} to look at'}")
    return 1 if problems else 0


# ---- veil arc extensions
def msg(ext_dir, manifest, text):
    """__MSG_name__ -> its text from _locales/<default_locale>/messages.json (Chromium lookup is case-insensitive)."""
    m = re.fullmatch(r"__MSG_(.+)__", text or "")
    if not m:
        return text
    for loc in (manifest.get("default_locale"), "en", "en_US"):
        f = os.path.join(ext_dir, "_locales", loc or "", "messages.json")
        if loc and os.path.exists(f):
            try:
                msgs = {k.lower(): v for k, v in json.load(open(f, encoding="utf-8-sig")).items()}
                v = msgs.get(m.group(1).lower(), {}).get("message")
                if v:
                    return v
            except (ValueError, OSError):
                pass
    return text


def arc_extensions(arc_dir):
    ud = os.path.join(arc_dir, "User Data")
    out = {}
    for prof in sorted(glob.glob(os.path.join(ud, "*", "Extensions"))):
        pname = os.path.basename(os.path.dirname(prof))
        for ext in sorted(os.listdir(prof)):
            vers = sorted(glob.glob(os.path.join(prof, ext, "*", "manifest.json")))
            if not vers:
                continue
            try:
                man = json.load(open(vers[-1], encoding="utf-8-sig"))
            except (ValueError, OSError):
                continue
            if "theme" in man:
                continue
            name = msg(os.path.dirname(vers[-1]), man, man.get("name") or ext)
            if not man.get("update_url") and not man.get("key"):
                continue          # built into Arc, not one you installed
            out.setdefault(ext, {"name": name, "profiles": set()})["profiles"].add(pname)
    return out


def zen_addons(profile):
    f = os.path.join(profile, "extensions.json")
    if not os.path.exists(f):
        return []
    data = json.load(open(f, encoding="utf-8"))
    return [{"name": (a.get("defaultLocale") or {}).get("name") or a.get("id"), "active": a.get("active")}
            for a in data.get("addons") or []
            if a.get("type") == "extension" and a.get("location") == "app-profile"]


def key(name):
    n = name.lower()
    n = re.sub(r"\b(for|chrome|google|extension|browser|add-?on|the)\b", " ", n)
    n = re.sub(r"[-–—:|].*$", "", n) if len(re.sub(r"[-–—:|].*$", "", n).strip()) >= 4 else n
    return re.sub(r"[^a-z0-9]", "", n)


def ext_hit(name, zkeys):
    k = key(name)
    return zkeys.get(k) or next((z for zk, z in zkeys.items() if len(k) >= 5 and len(zk) >= 5 and (k in zk or zk in k)), None)


def cmd_extensions(a):
    arc, prof = paths(a)
    exts = arc_extensions(os.path.expanduser(a.arc_dir))
    zen = zen_addons(prof)
    zkeys = {key(z["name"]): z for z in zen}
    print(f"{B}veil · Arc extensions in Zen{N}  {D}(Zen uses Firefox add-ons: each one is installed again from addons.mozilla.org){N}")
    if not exts:
        print("  no extensions you installed in Arc")
        return 0
    missing = []
    for ext in sorted(exts.values(), key=lambda e: e["name"].lower()):
        hit = ext_hit(ext["name"], zkeys)
        if hit:
            print(f"  {G}✅{N} {ext['name']}  {D}→ {hit['name']}{'' if hit['active'] else ' (turned off in Zen)'}{N}")
        else:
            missing.append(ext)
    for ext in missing:
        url = "https://addons.mozilla.org/firefox/search/?q=" + quote(re.sub(r"\s*[-–—:|].*$", "", ext["name"]) or ext["name"])
        print(f"  {Y}⚠️ {N} {ext['name']}  {D}not in Zen: {url}{N}")
    print(f"\n  {len(exts) - len(missing)}/{len(exts)} in Zen" + (f"; {len(missing)} to install" if missing else ""))
    if missing and a.open:
        app = zen_app()
        for ext in missing:
            url = "https://addons.mozilla.org/firefox/search/?q=" + quote(re.sub(r"\s*[-–—:|].*$", "", ext["name"]) or ext["name"])
            subprocess.call(["open", "-a", app, url] if app else ["open", url])
        print(f"  opened {len(missing)} search page(s){' in Zen' if app else ''}")
    elif missing:
        print(f"  {D}veil arc extensions --open opens each search page in Zen{N}")
    return 0


# ---- veil arc tabs
def ask(prompt):
    try:
        with open("/dev/tty") as tty:
            sys.stdout.write(prompt); sys.stdout.flush()
            return tty.readline().strip().lower()
    except OSError:
        return "q"


def cmd_tabs(a):
    arc, prof = paths(a)
    plan = arc_plan(arc)
    zen = zen_state(prof) or {"spaces": []}
    open_now = {norm_url(u) for s in zen["spaces"] for u in s["unpinned"] + [t["url"] for t in s["pinned"]]}
    todo = []
    for sp in plan["spaces"]:
        tabs = [t for t in sp["unpinned"] if norm_url(t["url"]) not in open_now]
        if tabs:
            todo.append((sp, tabs))
    print(f"{B}veil · Arc's unpinned (Today) tabs → Zen{N}  {D}(Zen's import skips them; veil asks Zen to open them, nothing else){N}")
    fav = [t for t in missing_favorites(plan, zen_state(prof) or {"essentials": []}) if norm_url(t["url"]) not in open_now] \
        if os.path.exists(os.path.join(prof, "zen-sessions.jsonlz4")) else []
    if fav:
        todo.append(({"title": "Essentials (Arc Favorites)", "ess": True}, fav))
    if not todo:
        print("  none left: every unpinned Arc tab and Favorite is already in Zen")
        return 0
    for sp, tabs in todo:
        print(f"  {sp['title']}: {len(tabs)} tab(s)")
        for t in tabs[:a.show]:
            print(f"      {t['title'][:70] or t['url']}  {D}{t['url'][:80]}{N}")
        if len(tabs) > a.show:
            print(f"      {D}… and {len(tabs) - a.show} more{N}")
    if a.dry_run:
        print(f"\n  {D}dry run: nothing opened{N}")
        return 0
    app = zen_app()
    if not app:
        sys.exit("  Zen.app not found in /Applications")
    print(f"\n  For each space: in Zen, switch to it and click a {B}normal{N} tab (links opened from outside go into the")
    print("  space in front, and into Glance if an Essential is selected). Then Enter here. s = skip, q = stop.")
    opened = 0
    for sp, tabs in todo:
        r = ask(f"  {B}{sp['title']}{N} ({len(tabs)}) ready? [Enter/s/q] ")
        if r == "q":
            break
        if r == "s":
            continue
        subprocess.call(["open", "-a", app] + [t["url"] for t in tabs])
        opened += len(tabs)
        if sp.get("ess"):
            print(f"      now in Zen: right-click each new tab > {B}Add to Essentials{N}"
                  f"  {D}(greyed out = Zen's limit: veil arc settings raises it, then reopen Zen){N}")
    print(f"  opened {opened} tab(s); veil arc check shows what is where")
    return 0


# ---- veil arc settings: Arc's default shortcuts and behaviour, where Zen's differ (Zen 1.25.1b defaults)
# Arc's defaults: resources.arc.net "Keyboard Shortcuts". Same in Zen already: ⌘S sidebar, ⌘⌥N Little Arc, ⇧⌘C copy
# URL, ⌥⇧⌘C as Markdown, ⇧⌘K clear unpinned, ⌘⌥←/→ spaces, ⌘L, ⌘T, ⌥-click split view.
KEYS = [  # id, what, Arc's key, new value, pick (a choice, not taken by Enter)
    ("zen-toggle-pin-tab", "pin or unpin tab", "⌘D (Zen: ⇧⌘D)", {"modifiers": "accel", "key": "D"}, False),
    ("addBookmarkAsKb", "bookmark this page: off, so ⌘D can pin (Bookmarks menu still works)", "Arc: no key", {}, False),
    ("zen-split-view-vertical", "add split view", "⌃⇧+ (Zen: ⌥⌘V)", {"modifiers": "control,shift", "key": "+"}, True),
    ("zen-split-view-unsplit", "close split view", "⌃⇧- (Zen: ⌥⌘U)", {"modifiers": "control,shift", "key": "-"}, True),
]
PREFS = [  # pref, value, what, Zen 1.25.1b's default (prefs/zen/*.yaml; Firefox's for browser.*), pick
    ("browser.ctrlTab.sortByRecentlyUsed", True, "⌃Tab goes through recently used tabs, like Arc", False, False),
    # Look (8 Dec 2026). Arc's sidebar is translucent, its spaces carry their own colours, no toolbar above the page.
    ("zen.theme.acrylic-sidebar", True, "look: frosted-glass sidebar like Arc (on in Zen's Twilight builds, "
     "off in stable; takes effect after a Zen restart)", False, False),
    ("zen.theme.gradient.show-custom-colors", True, "look: custom colours in the space theme picker, to type "
     "Arc's colours (veil arc check lists them)", False, False),
    ("zen.view.use-single-toolbar", True, "look: address bar in the sidebar, no toolbar above the page, like Arc",
     True, False),
    ("zen.view.compact.hide-toolbar", True, "look: in compact mode (⌘S) the toolbar hides too, only the page shows",
     False, False),
    ("zen.theme.border-radius", 12, "look: rounder page corners (Mac default 10-11 px; 12 is a taste pick)", -1, True),
    ("zen.theme.content-element-separation", 6, "look: tighter gap around the page (default 8; taste pick)", 8, True),
]
NO_EQUIV = [
    "Arc archives unpinned tabs after 12 hours (or your choice): Zen keeps them; ⇧⌘K clears them, like Arc",
    "Arc's settings you changed yourself (sidebar side, archive time, search engine...) are not read: set them in Zen > Settings",
    "Boosts: Zen has Boosts and Mods (Zen > Settings); Notes and Easels have no Zen version",
]


def prefs_line(name, val):
    v = "true" if val is True else "false" if val is False else json.dumps(val)
    return f'user_pref("{name}", {v});'


def cmd_settings(a):
    _, prof = paths(a)
    ck = os.path.join(prof, "customKeys.json")
    cur = json.load(open(ck, encoding="utf-8")) if os.path.exists(ck) else {}
    pj = os.path.join(prof, "prefs.js")
    ptext = open(pj, encoding="utf-8").read() if os.path.exists(pj) else ""
    plan = []
    for kid, what, arc, val, pick in KEYS:
        if cur.get(kid) == val:
            continue
        was = "your own key" if kid in cur else "Zen's default"
        plan.append(("key", kid, what, arc, val, pick, was))
    prefs = [(n, v, w, d, pk) for n, v, w, d, pk in PREFS]
    if os.path.exists(arc_path(a)) and os.path.exists(os.path.join(prof, "zen-sessions.jsonlz4")):
        z = zen_state(prof)
        need = len(z["essentials"]) + len(missing_favorites(arc_plan(arc_path(a)), z))
        if need > ess_limit(prof):
            prefs.append(("zen.tabs.essentials.max", need,
                          f"room for all of Arc's Favorites as Essentials: limit {ess_limit(prof)} → {need}",
                          ESS_MAX_DEFAULT, False))
    for name, val, what, default, pick in prefs:
        mine = user_pref(prof, name)
        if (mine if mine is not None else default) == val:
            continue
        plan.append(("pref", name, what, None, val, pick, "your value" if mine is not None else "Zen's default"))
    print(f"{B}veil · Arc's shortcuts, behaviour and look in Zen{N}  {D}(Arc's defaults where Zen's differ; Zen's own settings files){N}")
    for n in NO_EQUIV:
        print(f"  {D}ℹ️  {n}{N}")
    if not plan:
        print(f"  {G}✅{N} Zen already has Arc's keys, ⌃Tab order and look")
        return 0
    print("\n  dry run, nothing changed yet:")
    for i, (kind, ident, what, arc, val, pick, was) in enumerate(plan, 1):
        tag = f" {Y}pick{N}" if pick else ""
        if kind == "key":
            sym = {"accel": "⌘", "control": "⌃", "shift": "⇧", "alt": "⌥"}
            new = "cleared" if not val else "".join(sym[m] for m in val["modifiers"].split(",")) + val["key"]
            print(f"  {i}. {what}: {arc}{tag}\n       customKeys.json  {ident} = {new}  {D}(undo: back to {was}){N}")
        else:
            print(f"  {i}. {what}\n       prefs.js  {prefs_line(ident, val)}  {D}(undo: back to {was}){N}")
    if a.dry_run:
        return 0
    while zen_running():
        if ask("\n  Quit Zen (⌘Q) first: it rewrites both files when it quits. Then Enter (q = stop) ") == "q":
            print("  nothing changed")
            return 0
    r = ask(f"\n  Enter = all but {Y}pick{N}, numbers (1 3), a = all, n = none: ")
    if r == "n" or r == "q":
        print("  nothing changed")
        return 0
    if r == "a":
        sel = list(range(len(plan)))
    elif r == "":
        sel = [i for i, p in enumerate(plan) if not p[5]]
    else:
        sel = sorted({int(x) - 1 for x in re.findall(r"\d+", r) if 0 < int(x) <= len(plan)})
    if not sel:
        print("  nothing chosen, nothing changed")
        return 0
    stamp = _dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    bdir = os.path.join(STATE, "arc-zen", stamp)
    os.makedirs(bdir, mode=0o700, exist_ok=True)
    undo = ["#!/bin/bash", "# puts Zen's files back as they were before veil arc settings (quit Zen first)", "set -e"]
    for f in (ck, pj):
        if os.path.exists(f):
            shutil.copy2(f, os.path.join(bdir, os.path.basename(f)))
            undo.append(f'cp {json.dumps(os.path.join(bdir, os.path.basename(f)))} {json.dumps(f)}')
        else:
            undo.append(f'rm -f {json.dumps(f)}')
    with open(os.path.join(bdir, "undo.sh"), "w") as u:
        u.write("\n".join(undo) + "\n")
    os.chmod(os.path.join(bdir, "undo.sh"), 0o700)
    new_keys, new_prefs = dict(cur), []
    for i in sel:
        kind, ident, _, _, val, _, _ = plan[i]
        if kind == "key":
            new_keys[ident] = val
        else:
            new_prefs.append((ident, val))
    if new_keys != cur:
        replace_text(ck, json.dumps(new_keys))
    if new_prefs:
        lines = [l for l in ptext.splitlines() if not any(f'user_pref("{n}",' in l for n, _ in new_prefs)]
        lines += [prefs_line(n, v) for n, v in new_prefs]
        replace_text(pj, "\n".join(lines) + "\n")
    # verify by reading back
    got = json.load(open(ck, encoding="utf-8")) if os.path.exists(ck) else {}
    ptext2 = open(pj, encoding="utf-8").read() if os.path.exists(pj) else ""
    for i in sel:
        kind, ident, what, _, val, _, _ = plan[i]
        ok = got.get(ident) == val if kind == "key" else prefs_line(ident, val) in ptext2
        print(f"  {G + '✅' if ok else R + '❌'}{N} {what}")
    print(f"  backup and undo: {bdir.replace(os.path.expanduser('~'), '~')}/undo.sh   {D}(open Zen: the keys show in about:keyboard){N}")
    return 0


# ---- veil arc sync: everything above in the order that works, then check again
def cmd_sync(a):
    """check -> extensions (asks to open the missing ones) -> settings (Zen quit) -> tabs (Zen open) -> check."""
    a.dry_run = getattr(a, "dry_run", False)
    a.show, a.open = 5, False
    step = lambda n, t: print(f"\n{B}── {n}/5 {t}{N}")
    step(1, "does Zen match Arc?")
    first = cmd_check(a)
    if first and not any(s["name"] for s in (zen_state(paths(a)[1]) or {"spaces": []})["spaces"]):
        print("  Zen has no spaces from Arc yet: run Zen's import first (veil arc zen), then veil arc sync again")
        return 1
    step(2, "extensions")
    exts = arc_extensions(os.path.expanduser(a.arc_dir))
    zk = {key(z["name"]): z for z in zen_addons(paths(a)[1])}
    missing = [e for e in exts.values() if not ext_hit(e["name"], zk)]
    cmd_extensions(a)
    if missing and not a.dry_run and ask(f"  open the {len(missing)} search page(s) in Zen now? [Enter = yes / n] ") in ("", "y", "yes"):
        a.open = True
        app = zen_app()
        for e in missing:
            url = "https://addons.mozilla.org/firefox/search/?q=" + quote(re.sub(r"\s*[-–—:|].*$", "", e["name"]) or e["name"])
            subprocess.call(["open", "-a", app, url] if app else ["open", url])
        print("  opened: click Add to Firefox on each, they install into Zen")
    step(3, "Arc's keys, Ctrl+Tab, Essentials limit  (Zen quit)")
    cmd_settings(a)
    step(4, "unpinned (Today) tabs and missing Essentials  (Zen open)")
    if not a.dry_run and not zen_running():
        ask("  open Zen now, then Enter ")
    cmd_tabs(a)
    if a.dry_run:
        return first
    step(5, "check again")
    if zen_running():
        print(f"  {D}(Zen is open: this is Zen as last saved; quit it and run veil arc check for the latest){N}")
    return cmd_check(a)


# ---- veil scan: Zen's privacy (zen-scan prints id<TAB>status<TAB>title<TAB>detail<TAB>fix per check; counts and
# setting values only, never passwords, sites or history). veil fix changes them with zen-pref.
ALL_SITES = {"<all_urls>", "*://*/*", "http://*/*", "https://*/*"}


def zen_scan(prof):
    rows = []
    pref = lambda n: user_pref(prof, n)
    v = pref("browser.contentblocking.category")
    if v == "strict":
        rows.append(("zen_etp", "ok", "Zen: tracking protection", "Strict", ""))
    elif v == "custom":
        rows.append(("zen_etp", "info", "Zen: tracking protection", "Custom (your own choice of what is blocked)", ""))
    else:
        rows.append(("zen_etp", "warn", "Zen: tracking protection", "Standard: Strict also blocks cross-site cookies, "
                     "fingerprinters and cryptominers", "veil fix zen"))
    if pref("dom.security.https_only_mode") is True:
        rows.append(("zen_https", "ok", "Zen: HTTPS-Only", "on in all windows", ""))
    else:
        rows.append(("zen_https", "warn", "Zen: HTTPS-Only", "off: a page can load over plain http, readable on the network",
                     "veil fix zen"))
    m = pref("network.trr.mode")
    if m == 2:
        rows.append(("zen_doh", "ok", "Zen: DNS over HTTPS", "Increased (falls back to your DNS, so local names keep working)", ""))
    elif m == 3:
        ex = pref("network.trr.excluded-domains") or ""
        rows.append(("zen_doh", "ok", "Zen: DNS over HTTPS", f"Max{'; exceptions: ' + ex if ex else ' (local-only names need exceptions)'}", ""))
    else:
        rows.append(("zen_doh", "warn", "Zen: DNS over HTTPS", "off: whoever answers your DNS sees each site you visit "
                     "(skip it if a DNS filter on your network, such as Pi-hole, should see Zen's lookups)", "veil fix zen"))
    on = [n for n in ("datareporting.healthreport.uploadEnabled", "toolkit.telemetry.enabled",
                      "datareporting.policy.dataSubmissionEnabled") if pref(n) is True]
    rows.append(("zen_telemetry", "bad", "Zen: telemetry", "turned on: " + ", ".join(on), "veil fix zen") if on
                else ("zen_telemetry", "ok", "Zen: telemetry", "off (Zen's default)", ""))
    # more Firefox settings (8 Dec 2026). A setting not in prefs.js is Zen's default; these say "not turned
    # off/on in Zen" then, since veil doesn't read Zen's built-in defaults.
    if pref("privacy.globalprivacycontrol.enabled") is True:
        rows.append(("zen_gpc", "ok", "Zen: Global Privacy Control", "on: sites are told not to sell or share your data", ""))
    else:
        rows.append(("zen_gpc", "warn", "Zen: Global Privacy Control", "not turned on: sites aren't told not to sell or share your data", "veil fix zen"))
    if pref("media.peerconnection.ice.default_address_only") is True or pref("media.peerconnection.enabled") is False:
        rows.append(("zen_webrtc", "ok", "Zen: local address in video calls", "hidden: sites see only your public address", ""))
    else:
        rows.append(("zen_webrtc", "warn", "Zen: local address in video calls", "not limited: a site can read your local network "
                     "address through WebRTC", "veil fix zen"))
    pre = [n for n, off in (("network.prefetch-next", False), ("network.predictor.enabled", False),
                            ("network.dns.disablePrefetch", True)) if pref(n) is not off]
    if pre:
        rows.append(("zen_prefetch", "warn", "Zen: connecting ahead of your clicks", "not turned off: " + ", ".join(pre)
                     + " (Zen may connect to links and sites you haven't opened)", "veil fix zen"))
    else:
        rows.append(("zen_prefetch", "ok", "Zen: connecting ahead of your clicks", "off", ""))
    if pref("browser.search.suggest.enabled") is False:
        rows.append(("zen_suggest", "ok", "Zen: search suggestions", "off: what you type goes to the search engine only on Enter", ""))
    else:
        rows.append(("zen_suggest", "warn", "Zen: search suggestions", "not turned off: what you type in the address bar goes "
                     "to the search engine as you type", "veil fix zen"))
    # (8 Dec 2026) more settings: name, wanted values, title, ok text, warn text
    for cid, want, title, ok, bad in (
        ("zen_passsave", {"signon.rememberSignons": False}, "Zen: offers to save passwords",
         "off: passwords go only to your password manager", "not turned off: Zen offers to keep passwords in its profile too"),
        ("zen_autofill", {"extensions.formautofill.addresses.enabled": False, "extensions.formautofill.creditCards.enabled": False},
         "Zen: saves addresses and cards", "off", "not turned off: Zen may keep addresses and card numbers in its profile"),
        ("zen_askperms", {"permissions.default.geo": 2, "permissions.default.desktop-notification": 2},
         "Zen: sites asking for location or notifications", "blocked (allow a site by hand when you need it)",
         "not blocked: any site can ask"),
        ("zen_referer", {"network.http.referer.XOriginTrimmingPolicy": 2}, "Zen: what the next site learns",
         "only the site you came from, not the page", "not trimmed: on some sites the next site can see the full page address you came from"),
        ("zen_netcheck", {"network.captive-portal-service.enabled": False, "network.connectivity-service.enabled": False},
         "Zen: checking in with Mozilla on each network", "off", "not turned off: Zen contacts Mozilla's servers when your network changes")):
        left = [n for n, v in want.items() if pref(n) != v or isinstance(pref(n), bool) != isinstance(v, bool)]
        rows.append((cid, "ok", title, ok, "") if not left else
                    (cid, "warn", title, bad + " (" + ", ".join(left) + ")", "veil fix zen"))
    lf = os.path.join(prof, "logins.json")
    n = 0
    if os.path.exists(lf):
        try:
            n = len(json.load(open(lf, encoding="utf-8")).get("logins") or [])
        except (ValueError, OSError):
            n = 0
    if n:
        rows.append(("zen_passwords", "warn", "Zen: saved passwords", f"{n} saved in Zen (an Arc import copies Arc's): if your "
                     "password manager has them, delete them in Zen > Settings > Passwords", "Zen > Settings > Passwords"))
    else:
        rows.append(("zen_passwords", "ok", "Zen: saved passwords", "none in Zen", ""))
    wide = []
    ef = os.path.join(prof, "extensions.json")
    if os.path.exists(ef):
        try:
            for ad in json.load(open(ef, encoding="utf-8")).get("addons") or []:
                if ad.get("type") == "extension" and ad.get("location") == "app-profile" and ad.get("active"):
                    origins = set(((ad.get("userPermissions") or {}).get("origins")) or [])
                    if origins & ALL_SITES:
                        wide.append((ad.get("defaultLocale") or {}).get("name") or ad.get("id"))
        except (ValueError, OSError):
            pass
    data, why, todo = containers_state(prof)
    names = [c[0] for c in containers_conf()]
    if data is None:
        rows.append(("zen_containers", "na", "Zen: containers for tracking services", why, ""))
    elif todo or pref(SWITCH_PREF) is not True:
        what = ", ".join(f"{n} ({len(m)} site{'s' if len(m) > 1 else ''})" for n, m in todo) or "sites assigned, switching off"
        rows.append(("zen_containers", "warn", "Zen: containers for tracking services",
                     f"not set up: {what}. Their logins and cookies are shared with every other site you open", "veil fix zen"))
    else:
        rows.append(("zen_containers", "ok", "Zen: containers for tracking services", "each in its own: " + ", ".join(names), ""))
    ubo = False
    if os.path.exists(ef):
        try:
            ubo = any(ad.get("id") == UBLOCK_ID and ad.get("active") for ad in json.load(open(ef, encoding="utf-8")).get("addons") or [])
        except (ValueError, OSError):
            pass
    rows.append(("zen_ublock", "ok", "Zen: uBlock Origin", "installed and on", "") if ubo else
                ("zen_ublock", "warn", "Zen: uBlock Origin", "not installed: Strict mode blocks known trackers, uBlock Origin "
                 "also blocks ads and many more trackers", "veil fix zen"))
    if wide:
        rows.append(("zen_ext_sites", "info", "Zen: add-ons that can read every site", f"{len(wide)}: " + ", ".join(sorted(wide)), ""))
    return rows


UBLOCK_ID = "uBlock0@raymondhill.net"   # uBlock Origin's add-on id on addons.mozilla.org
UBLOCK_PAGE = "https://addons.mozilla.org/firefox/addon/ublock-origin/"
ZEN_FIX = {  # check id -> prefs it sets (veil fix zen)
    "zen_etp": {"browser.contentblocking.category": "strict"},
    "zen_https": {"dom.security.https_only_mode": True},
    "zen_doh": {"network.trr.mode": 2},
    "zen_telemetry": {"datareporting.healthreport.uploadEnabled": False, "toolkit.telemetry.enabled": False,
                      "datareporting.policy.dataSubmissionEnabled": False},
    "zen_gpc": {"privacy.globalprivacycontrol.enabled": True},
    "zen_webrtc": {"media.peerconnection.ice.default_address_only": True},
    "zen_prefetch": {"network.prefetch-next": False, "network.predictor.enabled": False, "network.dns.disablePrefetch": True},
    "zen_suggest": {"browser.search.suggest.enabled": False},
    "zen_passsave": {"signon.rememberSignons": False},
    "zen_autofill": {"extensions.formautofill.addresses.enabled": False, "extensions.formautofill.creditCards.enabled": False},
    "zen_askperms": {"permissions.default.geo": 2, "permissions.default.desktop-notification": 2},
    "zen_referer": {"network.http.referer.XOriginTrimmingPolicy": 2},
    "zen_netcheck": {"network.captive-portal-service.enabled": False, "network.connectivity-service.enabled": False},
}


def zen_pref_cmd(prof, args):
    """zen-pref set NAME=JSON ... | undo NAME ...: waits for Zen to quit, keeps each old line for undo."""
    while zen_running():
        if ask("    Quit Zen (⌘Q): it rewrites its settings when it quits. Then Enter (q = stop) ") == "q":
            return 1
    pj = os.path.join(prof, "prefs.js")
    lines = open(pj, encoding="utf-8").read().splitlines() if os.path.exists(pj) else []
    udir = os.path.join(STATE, "zen-prefs-undo")
    os.makedirs(udir, mode=0o700, exist_ok=True)
    mode, items = args[0], args[1:]
    for it in items:
        name = it.split("=", 1)[0]
        old = [l for l in lines if l.startswith(f'user_pref("{name}",')]
        lines = [l for l in lines if not l.startswith(f'user_pref("{name}",')]
        uf = os.path.join(udir, name + ".txt")
        if mode == "set":
            if not os.path.exists(uf):
                with open(uf, "w") as f:
                    f.write("\n".join(old))
            lines.append(f'user_pref("{name}", {json.dumps(json.loads(it.split("=", 1)[1]))});')
        elif mode == "undo":
            if os.path.exists(uf):
                lines += [l for l in open(uf).read().splitlines() if l]
                os.remove(uf)
    replace_text(pj, "\n".join(lines) + "\n")
    return 0


# ---- containers for services that track you (veil fix zen). Format from Firefox 161's ContextualIdentityService
# (toolkit/components/contextualidentity; Zen 1.25 is Firefox 161): containers.json version 8 =
# {version, lastUserContextId, identities[{userContextId, public, icon, color, name}], siteAssociations{host: id}}.
# A navigation to a host in siteAssociations opens in that container when privacy.containers.switchDuringNavigation
# .enabled is on (off by default in Firefox 161). Hosts match exactly.
CONTAINERS_VERSION = 8
SWITCH_PREF = "privacy.containers.switchDuringNavigation.enabled"


def containers_conf():
    """[(name, color, icon, [hosts])] from ~/.config/veil/zen-containers.conf, else lib/zen_containers.conf."""
    own = os.path.join(STATE, "zen-containers.conf")
    path = own if os.path.exists(own) else os.path.join(os.path.dirname(os.path.abspath(__file__)), "zen_containers.conf")
    out = []
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, color, icon, hosts = (line.split("|") + ["", "", ""])[:4]
        out.append((name.strip(), color.strip(), icon.strip(), hosts.split()))
    return out


def containers_state(prof):
    """-> (data or None, why-not, [(name, missing hosts)] still to do)."""
    cj = os.path.join(prof, "containers.json")
    if not os.path.exists(cj):
        return None, "Zen hasn't written containers.json yet: open Zen once", []
    try:
        data = json.load(open(cj, encoding="utf-8"))
    except (ValueError, OSError):
        return None, "containers.json can't be read", []
    if data.get("version") != CONTAINERS_VERSION:
        return None, f"containers.json is version {data.get('version')}; veil writes version {CONTAINERS_VERSION} (Firefox 161)", []
    ids = {i.get("name"): i.get("userContextId") for i in data.get("identities") or [] if i.get("public")}
    sa = data.get("siteAssociations") or {}
    todo = []
    for name, _, _, hosts in containers_conf():
        # a site you put in another container yourself counts as done (zen-containers set leaves it there)
        miss = [h for h in hosts if name not in ids or not sa.get(h)]
        if miss:
            todo.append((name, miss))
    return data, "", todo


def zen_containers(prof, mode):
    """zen-containers set | undo: waits for Zen to quit; keeps the first containers.json it changed for undo."""
    while zen_running():
        if ask("    Quit Zen (⌘Q): it rewrites containers.json when it quits. Then Enter (q = stop) ") == "q":
            return 1
    cj = os.path.join(prof, "containers.json")
    udir = os.path.join(STATE, "zen-containers-undo")
    os.makedirs(udir, mode=0o700, exist_ok=True)
    bk = os.path.join(udir, "containers.json")
    if mode == "undo":
        if os.path.exists(bk):
            replace_text(cj, open(bk, encoding="utf-8").read())
            os.remove(bk)
        return zen_pref_cmd(prof, ["undo", SWITCH_PREF])
    data, why, _ = containers_state(prof)
    if data is None:
        print("    " + why, file=sys.stderr)
        return 1
    if not os.path.exists(bk):
        replace_text(bk, open(cj, encoding="utf-8").read())
    idents = data.setdefault("identities", [])
    sa = data.setdefault("siteAssociations", {})
    kept = []
    for name, color, icon, hosts in containers_conf():
        ident = next((i for i in idents if i.get("public") and i.get("name") == name), None)
        if ident is None:
            uid = int(data.get("lastUserContextId") or 0) + 1
            data["lastUserContextId"] = uid
            ident = {"userContextId": uid, "public": True, "icon": icon, "color": color, "name": name}
            idents.append(ident)
        for h in hosts:
            other = sa.get(h)
            if other and other != ident["userContextId"]:
                kept.append(h)          # you put it in another container yourself: left as it is
                continue
            sa[h] = ident["userContextId"]
    replace_text(cj, json.dumps(data))
    if kept:
        print("    left in the container you chose: " + " ".join(kept))
    return zen_pref_cmd(prof, ["set", f"{SWITCH_PREF}=true"])


def main():
    ap = argparse.ArgumentParser(prog="veil arc")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("discover", "check", "extensions", "tabs", "settings", "sync"):
        p = sub.add_parser(name)
        p.add_argument("--arc-file", default=ARC_FILE)
        p.add_argument("--arc-dir", default=ARC_DIR)
        p.add_argument("--zen-dir", default=ZEN_DIR)
        p.add_argument("--profile", help="a Zen profile folder (default: Zen's default profile)")
        if name in ("tabs", "settings", "sync"):
            p.add_argument("--dry-run", "-n", action="store_true")
        if name == "tabs":
            p.add_argument("--show", type=int, default=5, help="tabs listed per space (default 5)")
        if name == "extensions":
            p.add_argument("--open", action="store_true", help="open each missing one's search page in Zen")
    zs = sub.add_parser("zen-scan")
    zs.add_argument("--zen-dir", default=ZEN_DIR)
    zp = sub.add_parser("zen-pref")
    zp.add_argument("--zen-dir", default=ZEN_DIR)
    zp.add_argument("mode", choices=["set", "undo"])
    zp.add_argument("items", nargs="+")
    zc = sub.add_parser("zen-containers")
    zc.add_argument("--zen-dir", default=ZEN_DIR)
    zc.add_argument("mode", choices=["set", "undo"])
    zf = sub.add_parser("zen-fix-args")
    zf.add_argument("id")
    a = ap.parse_args()
    if a.cmd == "zen-fix-args":
        print(" ".join(f"{n}={json.dumps(v)}" for n, v in ZEN_FIX.get(a.id, {}).items()))
        return 0
    if a.cmd in ("zen-scan", "zen-pref", "zen-containers"):
        prof = zen_default_profile(os.path.expanduser(a.zen_dir))
        if not prof:
            return 0 if a.cmd == "zen-scan" else 1
        if a.cmd == "zen-containers":
            return zen_containers(prof, a.mode)
        if a.cmd == "zen-pref":
            return zen_pref_cmd(prof, [a.mode] + a.items)
        for r in zen_scan(prof):
            print("\t".join(x.replace("\t", " ") for x in r))
        return 0
    if a.cmd == "discover":
        print("veil arc discover: shapes only (names of fields, tables, columns; types; counts). No URLs, titles or names.")
        discover_arc(os.path.expanduser(a.arc_file))
        discover_zen(os.path.expanduser(a.zen_dir))
        return 0
    return {"check": cmd_check, "extensions": cmd_extensions, "tabs": cmd_tabs, "settings": cmd_settings,
            "sync": cmd_sync}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
