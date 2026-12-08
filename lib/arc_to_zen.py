#!/usr/bin/env python3
"""
arc_to_zen.py (veil arc) - Arc's Spaces, pinned tabs (with folders), unpinned tabs and Favorites
as a bookmarks HTML file that Zen (or any Firefox-based browser) imports. Read-only:
reads Arc's sidebar file, writes one new file, changes nothing in Arc or Zen. Offline. The file lists sites you use, so it is written mode 600:
delete it once Zen has imported it.

  veil arc                          write ~/.config/veil/Arc_Spaces_for_Zen.html
  veil arc --out FILE               somewhere else
  veil arc --arc-file FILE          another StorableSidebar.json (e.g. a backup)
  veil arc --pinned-only            skip each Space's unpinned ("Today") tabs

Then in Zen: Cmd+Shift+O -> Import and Backup -> Import Bookmarks from HTML.
Zen's own Arc import brings bookmarks, passwords and history, not Spaces or pinned tabs;
this fills that gap. Each Space becomes a folder: open it in a Zen workspace and pin the tabs.
"""
import argparse
import html
import json
import os
import sys
from datetime import date

ARC_FILE = os.environ.get(
    "ARC_SIDEBAR", "~/Library/Application Support/Arc/StorableSidebar.json")
# Not ~/Desktop: the file lists the sites you use, and Desktop may sync to iCloud. veil's own folder is private (700).
OUT_FILE = os.environ.get("ARC_ZEN_OUT", os.path.join(os.environ.get("VEIL_HOME", "~/.config/veil"), "Arc_Spaces_for_Zen.html"))


def pairs(seq):
    """Arc keeps lists as [id, obj, id, obj, ...]; some versions as [obj with "id", ...]. -> {id: obj}"""
    out = {}
    if not isinstance(seq, list):
        return out
    for i in range(len(seq) - 1):
        if isinstance(seq[i], str) and isinstance(seq[i + 1], dict):
            out[seq[i]] = seq[i + 1]
    for o in seq:
        if isinstance(o, dict) and isinstance(o.get("id"), str):
            out.setdefault(o["id"], o)
    return out


def after(marker, ids):
    """[{"pinned": {}}, "ID", {"unpinned": {}}, "ID"] -> the ID after marker."""
    for i, v in enumerate(ids if isinstance(ids, list) else []):
        if isinstance(v, dict) and marker in v and i + 1 < len(ids) and isinstance(ids[i + 1], str):
            return ids[i + 1]
    return None


def tab(item):
    return (item.get("data") or {}).get("tab") or {}


class Writer:
    def __init__(self, items):
        self.items, self.seen, self.lines = items, set(), []

    def item(self, iid, depth):
        if iid in self.seen or iid not in self.items:
            return 0
        self.seen.add(iid)
        it, pad = self.items[iid], "    " * depth
        url = tab(it).get("savedURL")
        if url:
            title = it.get("title") or tab(it).get("savedTitle") or url
            self.lines.append(f'{pad}<DT><A HREF="{html.escape(url, quote=True)}">{html.escape(title)}</A>')
            return 1
        return self.folder(it.get("title") or "Folder", it.get("childrenIds") or [], depth)

    def folder(self, title, children, depth):
        start = len(self.lines)
        pad = "    " * depth
        self.lines += [f"{pad}<DT><H3>{html.escape(title)}</H3>", f"{pad}<DL><p>"]
        n = sum(self.item(c, depth + 1) for c in children)
        if n == 0:
            del self.lines[start:]
            return 0
        self.lines.append(f"{pad}</DL><p>")
        return n

    def container(self, cid, title, depth):
        if not cid or cid not in self.items:
            return 0
        return self.folder(title, self.items[cid].get("childrenIds") or [], depth)


def main():
    ap = argparse.ArgumentParser(prog="veil arc", description=__doc__.split("\n\n")[0].strip(),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arc-file", default=ARC_FILE, help=f"Arc's sidebar file (default {ARC_FILE}, env ARC_SIDEBAR)")
    ap.add_argument("--out", default=OUT_FILE, help=f"bookmarks file to write (default {OUT_FILE}, env ARC_ZEN_OUT)")
    ap.add_argument("--pinned-only", action="store_true", help="leave out each Space's unpinned tabs")
    a = ap.parse_args()
    src, out = os.path.expanduser(a.arc_file), os.path.expanduser(a.out)

    if not os.path.exists(src):
        sys.exit(f"veil arc: no Arc sidebar file at {src} (is Arc installed and used on this Mac?)")
    with open(src, encoding="utf-8") as f:
        data = json.load(f)
    main_c = next((c for c in data.get("sidebar", {}).get("containers", [])
                   if isinstance(c, dict) and "spaces" in c and "items" in c), None)
    if main_c is None:
        sys.exit(f"veil arc: no Spaces found in {src}; Arc may have changed its file format")

    w = Writer(pairs(main_c["items"]))
    w.lines += ["<!DOCTYPE NETSCAPE-Bookmark-file-1>",
                '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
                "<TITLE>Bookmarks</TITLE>", "<H1>Bookmarks</H1>", "<DL><p>",
                f"    <DT><H3>Arc Import {date.today():%Y-%m-%d}</H3>", "    <DL><p>"]
    report, total = [], 0

    fav = sum(w.container(c, "Favorites (make these Zen Essentials)", 2)
              for c in main_c.get("topAppsContainerIDs") or [] if isinstance(c, str))
    if fav:
        report.append(("Favorites", fav, 0)); total += fav

    for space in pairs(main_c["spaces"]).values():
        title = space.get("title") or "Untitled Space"
        ids = space.get("newContainerIDs") or space.get("containerIDs") or []
        start = len(w.lines)
        w.lines += [f"        <DT><H3>{html.escape(title)}</H3>", "        <DL><p>"]
        p = w.container(after("pinned", ids), "Pinned", 3)
        u = 0 if a.pinned_only else w.container(after("unpinned", ids), "Unpinned tabs", 3)
        if p + u == 0:
            del w.lines[start:]
            continue
        w.lines.append("        </DL><p>")
        report.append((title, p, u)); total += p + u

    w.lines += ["    </DL><p>", "</DL><p>", ""]
    os.makedirs(os.path.dirname(out) or ".", mode=0o700, exist_ok=True)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(w.lines))
    os.chmod(out, 0o600)

    print("From Arc:")
    for name, p, u in report:
        print(f"  {name}: {p}" if name == "Favorites" else f"  {name}: {p} pinned, {u} unpinned")
    if not report:
        print("  nothing found")
    print(f"Total {total} links -> {out}")
    print("In Zen: Cmd+Shift+O -> Import and Backup -> Import Bookmarks from HTML")
    print("Then delete the file: it lists the sites you use.")


if __name__ == "__main__":
    main()
