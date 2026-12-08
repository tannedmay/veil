#!/usr/bin/env python3
"""veil: the approval mode of Claude Desktop's sessions, read from its session folders on this Mac.

Claude Desktop keeps each session (chats with tools, scheduled tasks) in ~/Library/Application Support/Claude/
local-agent-mode-sessions, with the permission mode the session ran in. "default" is Manual mode (Claude asks before
acting), as Anthropic's permission-mode docs say. Prints one line per session, newest first:
    kind<TAB>task<TAB>mode<TAB>days ago<TAB>memory
kind is "scheduled" or "chat"; task is the scheduled task's name (empty for chats); memory is true/false/empty.
Only these values are read; nothing else from the sessions is printed. Offline, read-only.
Usage: claude_sessions.py <claude dir> [days]   (sessions changed in the last <days> days, default 30)
"""
import os, re, sys, time

KEYS = {k: re.compile(rb'"%s"\s*:\s*("([A-Za-z0-9_-]{1,64})"|true|false)' % k.encode())
        for k in ("permissionMode", "sessionType", "scheduledTaskId", "memoryEnabled")}
MAX_FILE = 64 << 20


def last(rx, data):
    v = None
    for m in rx.finditer(data):
        v = (m.group(2) or m.group(1)).decode()
    return v


def main():
    root = os.path.join(sys.argv[1], "local-agent-mode-sessions")
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    if not os.path.isdir(root):
        return 1
    cutoff, now = time.time() - days * 86400, time.time()
    sessions = {}   # a session is a folder: the values of its files are combined, the newest file's value wins
    for d, _, names in os.walk(root):
        for n in names:
            if not n.endswith((".json", ".jsonl")):
                continue
            p = os.path.join(d, n)
            try:
                st = os.stat(p)
                if st.st_size > MAX_FILE or st.st_mtime < cutoff:
                    continue
                with open(p, "rb") as f:
                    data = f.read()
            except OSError:
                continue
            vals = {k: last(rx, data) for k, rx in KEYS.items()}
            if not any(vals.values()):
                continue
            s = sessions.setdefault(d, {"t": 0})
            for k, v in vals.items():
                if v is not None and (k not in s or st.st_mtime >= s.get(k + "_t", 0)):
                    s[k], s[k + "_t"] = v, st.st_mtime
            s["t"] = max(s["t"], st.st_mtime)
    for d, s in sorted(sessions.items(), key=lambda x: -x[1]["t"]):
        if "permissionMode" not in s:
            continue
        kind = "scheduled" if s.get("sessionType") == "scheduled" or s.get("scheduledTaskId") else "chat"
        print("\t".join([kind, s.get("scheduledTaskId", ""), s["permissionMode"], str(int((now - s["t"]) // 86400)), s.get("memoryEnabled", "")]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
