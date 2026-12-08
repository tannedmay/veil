#!/usr/bin/env python3
"""veil claude discover: which of Claude Desktop's settings are kept on this Mac, and where.

Reads Claude's own settings files (JSON in ~/Library/Application Support/Claude, the app's preferences plist) and prints
setting names with on/off and number values only. Text values are left out, except a short one-word value (e.g.
"manual") for a setting whose name says it's a mode or permission. Key names that look like paths, addresses or ids
are replaced by <name>. Nothing is changed, nothing goes online. Usage: claude_discover.py <claude dir> <plist> [--deep]
With --deep it also reads the app's local databases and session folders, and which login items start Claude (see deep()).
"""
import json, os, plistlib, re, sys

SKIP_DIRS = re.compile(r"cache|gpucache|indexeddb|local storage|session storage|blob_storage|crashpad|logs|vm_bundles|sentry|webstorage|shared dictionary", re.I)
MODEISH = re.compile(r"mode|permission|approv|allow|ask|policy|level|access|consent|auto", re.I)
WORD = re.compile(r"^[a-z][A-Za-z_-]{1,24}$")
ODDKEY = re.compile(r"[/@\\:]|^[0-9a-f-]{16,}$|^\d+$", re.I)
MAX_LINES = 3000


def walk(v, path, depth, out):
    if len(out) >= MAX_LINES or depth > 8:
        return
    if isinstance(v, bool):
        out.append(f"{path} = {'true' if v else 'false'}")
    elif isinstance(v, (int, float)):
        out.append(f"{path} = {v}")
    elif isinstance(v, str):
        last = path.rsplit(".", 1)[-1]
        if MODEISH.search(last) and WORD.match(v):
            out.append(f'{path} = "{v}"')
    elif isinstance(v, list):
        out.append(f"{path} = [list of {len(v)}]")
    elif isinstance(v, dict):
        for k, x in v.items():
            k = "<name>" if (ODDKEY.search(str(k)) or len(str(k)) > 60) else str(k)
            walk(x, f"{path}.{k}" if path else k, depth + 1, out)


def files(root):
    for d, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if not SKIP_DIRS.search(x)]
        if d[len(root):].count(os.sep) >= 2:
            dirs[:] = []
        for n in sorted(names):
            p = os.path.join(d, n)
            if n.endswith(".json") and os.path.getsize(p) < 2_000_000:
                yield p


# --deep: also the app's local databases (Local Storage, IndexedDB, Session Storage: Chromium's LevelDB files) and its
# session folders. Account settings the app has fetched can sit there as JSON text. Only setting names that match
# DEEPKEY are kept, with true/false, numbers and one-word values, counted (a key seen in 40 places is one line).
DEEPKEY = re.compile(r"permission|approv|mode|connector|tool|memory|always|allow|consent|login|schedul|train|improve|"
                     r"session|search|privacy|mcp|routine|trigger|autonom|bypass|incognito|history|retention|device", re.I)
PAIR = re.compile(rb'"([A-Za-z][A-Za-z0-9_]{2,48})"\s*:\s*(true|false|-?\d{1,12}|"[A-Za-z][A-Za-z_-]{0,24}")')
DBDIRS = re.compile(r"^(local storage|indexeddb|session storage|webstorage)$", re.I)
JSONDIRS = re.compile(r"session|cowork|spaces|plugin|remote|routine|schedul", re.I)
MAX_FILE, MAX_TOTAL = 64 << 20, 512 << 20


def scan_bytes(data, where, seen):  # counts files, not matches
    found = set()
    for raw in (data, data.replace(b"\x00", b"")):          # localStorage values are often UTF-16: drop the zero bytes
        for m in PAIR.finditer(raw):
            k = m.group(1).decode()
            if DEEPKEY.search(k):
                found.add((where, k, m.group(2).decode()))
    for x in found:
        seen[x] = seen.get(x, 0) + 1


def deep(root, out):
    seen, total = {}, 0
    for top in sorted(os.listdir(root)):
        tp = os.path.join(root, top)
        if not os.path.isdir(tp):
            continue
        db, js = DBDIRS.match(top), JSONDIRS.search(top)
        if not (db or js):
            continue
        for d, dirs, names in os.walk(tp):
            for n in names:
                p = os.path.join(d, n)
                try:
                    size = os.path.getsize(p)
                except OSError:
                    continue
                if size > MAX_FILE or total > MAX_TOTAL:
                    continue
                if db and not (n.endswith((".ldb", ".log")) or ".blob" in d):   # LevelDB tables/logs, IndexedDB blobs
                    continue
                if js and not db and not (n.endswith(".json") or n.endswith(".jsonl")):
                    continue
                try:
                    with open(p, "rb") as f:
                        data = f.read()
                except OSError:
                    continue
                total += size
                scan_bytes(data, top, seen)
    out.append(f"## deep: {len(seen)} setting value(s) in the app's databases and session folders ({total >> 20} MB read)")
    for (where, k, v), c in sorted(seen.items(), key=lambda x: (x[0][0].lower(), x[0][1].lower(), -x[1])):
        out.append(f"{where}: {k} = {v}" + (f"   (in {c} files)" if c > 1 else ""))


def login_items(out):
    import subprocess
    out.append("## login")
    tries = [("System Events login items", ["osascript", "-e", 'tell application "System Events" to get the name of every login item']),
             ("launch agents", ["/bin/sh", "-c", "ls ~/Library/LaunchAgents /Library/LaunchAgents 2>/dev/null | grep -i -e claude -e anthropic"]),
             ("launchd jobs", ["/bin/sh", "-c", "launchctl list 2>/dev/null | awk '{print $3}' | grep -i -e claude -e anthropic"])]
    for name, cmd in tries:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            v = " ".join(r.stdout.split())
            if name == "System Events login items":
                v = ", ".join(x.strip() for x in r.stdout.split(",") if re.search(r"claude|anthropic", x, re.I)) or "(no Claude among them)"
            out.append(f"{name}: {v or '(none)'}" + (f"  [exit {r.returncode}]" if r.returncode else ""))
        except Exception as e:
            out.append(f"{name}: (couldn't run: {type(e).__name__})")


def main():
    root, plist = sys.argv[1], sys.argv[2]
    is_deep = "--deep" in sys.argv[3:]
    home = os.path.expanduser("~")
    short = lambda p: p.replace(home, "~", 1)
    out, n = [], 0
    if os.path.isdir(root):
        out.append(f"# folders in {short(root)}: " + ", ".join(sorted(x for x in os.listdir(root) if os.path.isdir(os.path.join(root, x)))))
        for p in files(root):
            try:
                with open(p, encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                out.append(f"## {short(p)} (not readable as JSON)")
                continue
            n += 1
            out.append(f"## {short(p)}")
            walk(data, "", 0, out)
    if os.path.isfile(plist):
        try:
            with open(plist, "rb") as f:
                data = plistlib.load(f)
            n += 1
            out.append(f"## {short(plist)}")
            walk(data, "", 0, out)
        except Exception:
            out.append(f"## {short(plist)} (not readable)")
    if is_deep and os.path.isdir(root):
        deep(root, out)
        login_items(out)
    print("\n".join(out))
    return 0 if n else 1


if __name__ == "__main__":
    sys.exit(main())
