#!/usr/bin/env python3
"""veil: read iPhone privacy settings from an encrypted local backup (Finder), on this Mac, offline.

    iphone.py discover   list privacy-related settings files and their simple values, for mapping them to checks
    iphone.py check      answer the iPhone checklist questions whose settings the backup holds (id<TAB>yes|no<TAB>detail)

Only Apple's own settings files are read, straight into memory; nothing of the phone's data is written to disk
except the report (mode 600). Text values are hidden unless they look like a setting (e.g. "Contacts Only").
"""
import getpass, os, plistlib, re, sys, glob, datetime

BACKUPS = os.path.expanduser("~/Library/Application Support/MobileSync/Backup")
STATE = os.environ.get("VEIL_HOME", os.path.expanduser("~/.config/veil"))

# settings files that may hold the answers to checklists/iphone.txt (matched against the path, case-insensitive)
CANDIDATES = [
    "adlib", "advertising", "apptrackingtransparency", "tracking", "assistant", "siri", "intelligence", "generative",
    "chatgpt", "openai", "analytics", "otacrashcopier", "diagnostic", "crashreporter", "mobilemail", "mailprivacy",
    "mobilesafari", "safari", "webkit", "locationd", "routined", "coreroutine", "clients.plist", "keyboard",
    "com.apple.preferences.plist", "configurationprofiles", "effectiveusersettings", "privaterelay",
    "networkserviceproxy", "cloudd", "icloud", "findmy", "fmip", "passcode", "stolen", "dmd", "springboard",
    "notification", "bulletin", "lockscreen", "usbrestricted", "accessories", "sharingd", "airdrop", "tcc",
    "privacy", "safetycheck", "digitalseparation",
]
SETTINGLIKE = re.compile(r"(mode|policy|status|level|setting|enabled|opt|allow|show|preview|consent|state|authoriz)", re.I)

def latest_backup():
    best = None
    for d in glob.glob(os.path.join(BACKUPS, "*")):
        info = os.path.join(d, "Info.plist")
        if not os.path.isfile(os.path.join(d, "Manifest.db")) or not os.path.isfile(info):
            continue
        try:
            with open(info, "rb") as f: i = plistlib.load(f)
            with open(os.path.join(d, "Manifest.plist"), "rb") as f: m = plistlib.load(f)
        except Exception:
            continue
        date = i.get("Last Backup Date") or datetime.datetime.fromtimestamp(os.path.getmtime(info))
        row = (date, d, i.get("Product Type", "?"), i.get("Product Version", "?"), bool(m.get("IsEncrypted")))
        if best is None or row[0] > best[0]:
            best = row
    return best

def safe_key(k):
    k = str(k)  # a key can itself be an account, address or phone number: hide those
    return "<id>" if ("@" in k or re.fullmatch(r"\+?[\d ()-]{7,}", k)) else k

def flat(v, path=""):
    if isinstance(v, dict):
        for k, x in v.items():
            yield from flat(x, f"{path}.{safe_key(k)}" if path else safe_key(k))
    elif isinstance(v, list):
        if len(v) <= 12:
            for n, x in enumerate(v):
                yield from flat(x, f"{path}[{n}]")
        else:
            yield path, f"<list of {len(v)}>"
    elif isinstance(v, (bytes, bytearray)) and v[:6] == b"bplist":
        try:
            yield from flat(plistlib.loads(bytes(v)), path + "{plist}")
        except Exception:
            yield path, v
    else:
        yield path, v

def show(key, v):
    if isinstance(v, bool) or isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (bytes, bytearray)):
        return f"<data {len(v)} bytes>"  # nested plists are unpacked by flat()
    if isinstance(v, datetime.datetime):
        return "<date>"
    if isinstance(v, str):
        # bundle ids and setting words are fine; anything that could be a name, address or account is hidden
        if "@" not in v and len(v) <= 40 and (SETTINGLIKE.search(key) or re.fullmatch(r"[a-z0-9]+(\.[A-Za-z0-9_-]+)+", v)):
            return repr(v)
        return f"<text {len(v)} chars>"
    return f"<{type(v).__name__}>"

def open_backup(path):
    try:
        from iphone_backup_decrypt import EncryptedBackup
    except ImportError:
        sys.exit("missing library: veil iphone setup")
    pw = getpass.getpass("  iPhone backup password (the one set in Finder; not stored): ")
    b = EncryptedBackup(backup_directory=path, passphrase=pw)
    try:
        b.test_decryption()
    except Exception as e:
        sys.exit(f"  couldn't unlock the backup: {type(e).__name__}")
    return b

# --deep: the few files that hold the remaining answers, read whole (no 120-line limit), plus the names of any
# settings files about Advanced Data Protection, Private Relay or Stolen Device Protection
DEEP = [("HomeDomain", "Library/UserConfigurationProfiles/EffectiveUserSettings.plist"),
        ("HomeDomain", "Library/UserConfigurationProfiles/PublicInfo/PublicEffectiveUserSettings.plist"),
        ("RootDomain", "Library/Caches/locationd/clients.plist"),
        ("HomeDomain", "Library/Preferences/com.apple.locationd.plist"),
        ("HomeDomain", "Library/Preferences/com.apple.routined.plist"),
        ("AppDomain-com.apple.mobilemail", "Library/Preferences/com.apple.mobilemail.plist"),
        ("AppDomain-com.apple.mobilesafari", "Library/Preferences/com.apple.mobilesafari.plist"),
        ("HomeDomain", "Library/Preferences/com.apple.mobilesafarishared.plist"),
        ("HomeDomain", "Library/Preferences/com.apple.networkserviceproxy.plist"),
        ("HomeDomain", "Library/Preferences/com.apple.springboard.plist"),
        ("HomeDomain", "Library/Preferences/com.apple.adtracking.plist"),
        ("HomeDomain", "Library/Preferences/com.apple.cloudd.plist")]
DEEPNAMES = re.compile(r"(walrus|advanceddata|adp|pcs|privacyproxy|privaterelay|networkserviceproxy|stolen|dtoprotect|ratchet|tracking|routine|significant)", re.I)

def discover():
    deep = "--deep" in sys.argv
    lb = latest_backup()
    if not lb:
        sys.exit("  no iPhone backup on this Mac (or Terminal lacks Full Disk Access).\n"
                 "  Make one: connect the iPhone, Finder > your iPhone > Encrypt local backup > Back Up Now")
    date, path, model, ios, enc = lb
    print(f"  backup: {model}, iOS {ios}, {date:%Y-%m-%d %H:%M}")
    if not enc:
        sys.exit("  this backup isn't encrypted, and unencrypted backups leave out most settings.\n"
                 "  Finder > your iPhone > Encrypt local backup, then Back Up Now")
    b = open_backup(path)
    out = [f"# veil iphone discover{' --deep' if deep else ''} · {model} · iOS {ios} · backup {date:%Y-%m-%d}",
           "# Apple settings files only; text values hidden unless they look like a setting.", ""]
    with b.manifest_db_cursor() as cur:
        cur.execute("SELECT domain, relativePath FROM Files WHERE flags = 1 AND relativePath LIKE '%.plist' ORDER BY domain, relativePath")
        rows = cur.fetchall()
    picked = []
    if deep:
        out.append("# settings files whose names mention ADP, Private Relay, Stolen Device, tracking or locations:")
        out += [f"#   {d} {r}" for d, r in rows if DEEPNAMES.search(r) and ("com.apple" in r or d in ("HomeDomain", "RootDomain"))]
        rows = []
        picked = [(d, r) for d, r in DEEP]
    for domain, rel in rows:
        low = (domain + "/" + rel).lower()
        apple = "com.apple" in low or domain in ("HomeDomain", "RootDomain", "SystemPreferencesDomain", "ManagedPreferencesDomain") or "systemgroup.com.apple" in low
        if apple and any(c in low for c in CANDIDATES) and "/caches/" not in low.replace("caches/locationd", "") and "webkit/websitedata" not in low:
            picked.append((domain, rel))
    out.append(f"# {len(picked)} files of {len(rows)} plists")
    for domain, rel in picked:
        try:
            data = b.extract_file_as_bytes(rel, domain_like=domain)
            p = plistlib.loads(data)
        except Exception as e:
            out.append(f"\n## {domain} {rel}\n  (unreadable: {type(e).__name__})")
            continue
        out.append(f"\n## {domain} {rel}")
        n = 0
        for k, v in flat(p):
            out.append(f"  {k} = {show(k, v)}"); n += 1
            if n >= 120 and not deep:
                out.append("  ..."); break
    os.makedirs(STATE, exist_ok=True)
    rep = os.path.join(STATE, "iphone-discovery-deep.txt" if deep else "iphone-discovery.txt")
    fd = os.open(rep, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(out) + "\n")
    print(f"  read {len(picked)} settings files → {rep.replace(os.path.expanduser('~'), '~')}")
    print("  look it over, then attach it in the chat (it has no names, addresses or messages; text values are hidden)")

# ---------------------------------------------------------------------------------------------------- check
# Answers checklist questions from the backup. Each rule reads one setting whose meaning was confirmed on a real
# backup (iOS 27); anything else stays a question. Prints "id<TAB>yes|no<TAB>what it found" for veil to save.
def _get(b, rel, domain="HomeDomain"):
    try:
        return plistlib.loads(b.extract_file_as_bytes(rel, domain_like=domain))
    except Exception:
        return None

def _rb(eus, key):  # a user setting kept with the restrictions: restrictedBool.<key>.value
    try:
        return eus["restrictedBool"][key]["value"]
    except Exception:
        return None

def check():
    lb = latest_backup()
    if not lb:
        sys.exit("  no iPhone backup on this Mac (or Terminal lacks Full Disk Access)")
    date, path, model, ios, enc = lb
    age = (datetime.datetime.now() - date.replace(tzinfo=None)).days if isinstance(date, datetime.datetime) else 0
    print(f"  backup: {model}, iOS {ios}, {date:%Y-%m-%d %H:%M}" + (f"  (⚠️ {age} days old: Finder > Back Up Now for today's settings)" if age > 7 else ""), file=sys.stderr)
    if not enc:
        sys.exit("  this backup isn't encrypted, and unencrypted backups leave out the settings: Finder > Encrypt local backup")
    b = open_backup(path)
    out = []
    eus = _get(b, "Library/UserConfigurationProfiles/EffectiveUserSettings.plist") or {}
    v1, v2 = _rb(eus, "allowDiagnosticSubmission"), _rb(eus, "allowAppAnalytics")
    if v1 is not None:
        out.append(("ip_analytics", "no" if (v1 or v2) else "yes", "iPhone analytics " + ("on" if v1 else "off") + ", app developer sharing " + ("on" if v2 else "off")))
    v = _rb(eus, "allowApplePersonalizedAdvertising")
    if v is not None:
        out.append(("ip_ads", "no" if v else "yes", "Personalised Ads " + ("on" if v else "off")))
    sup = _get(b, "Library/Preferences/com.apple.assistant.support.plist") or {}
    v = sup.get("Siri Data Sharing Opt-In Status")
    if v in (1, 2):
        out.append(("ip_siri", "yes" if v == 2 else "no", "Improve Siri & Dictation " + ("off" if v == 2 else "on")))
    gp = _get(b, "Library/Preferences/com.apple.generativepartnerservicesettings.plist") or {}
    snap = [x for x in gp.get("siriExtensionProvidersMetricsSnapshot", []) if isinstance(x, dict) and x.get("isInstalled")]
    if snap:
        on = [x for x in snap if x.get("isEnabled")]
        out.append(("ip_ai", "no" if on else "yes", "ChatGPT extension " + ("on" if on else "off")))
    elif gp:
        out.append(("ip_ai", "yes", "ChatGPT extension not set up"))
    bb = _get(b, "Library/Preferences/com.apple.bulletinboard.plist") or {}  # BBContentPreviewsSetting: 0 Always, 1 When Unlocked, 2 Never
    v = _rb(eus, "forceLimitAdTracking")
    if v is not None:
        out.append(("ip_tracking", "yes" if v else "no", "Allow Apps to Request to Track " + ("off" if v else "on")))
    locked = {"allowLockScreenControlCenter": "Control Centre", "allowLockScreenNotificationsView": "Notification Centre",
              "allowLockScreenTodayView": "Today view", "allowPassbookWhileLocked": "Wallet", "allowAssistantWhileLocked": "Siri"}
    vals = {k: _rb(eus, k) for k in locked}
    if None not in vals.values() and bb.get("BBContentPreviewsSetting") in (0, 1, 2):
        on = [locked[k] for k, x in vals.items() if x]
        pv = bb["BBContentPreviewsSetting"]
        name = {0: "Always", 1: "When Unlocked", 2: "Never"}[pv]
        ok = not on and pv != 0
        out.append(("ip_lockscreen", "yes" if ok else "no", f"lock screen: previews {name}; " + (f"usable while locked: {', '.join(on)}" if on else "nothing usable while locked")))
    # location: clients.plist. Authorization 1 = Never, 2 = While Using, 4 = Always (the same bits as
    # SupportedAuthorizationMask; the Camera, which can't ask for Always, has mask 3 and shows 2). "i" = apps, "p" = system services
    cl = _get(b, "Library/Caches/locationd/clients.plist", "RootDomain") or {}
    if cl:
        always = sorted(k[1:].rstrip(":") for k, x in cl.items() if k.startswith("i") and isinstance(x, dict) and x.get("Authorization") == 4)
        out.append(("ip_location", "no" if always else "yes", ("location Always: " + ", ".join(always)) if always else "no app has location Always"))
        svc = {k.rstrip(":").split("/")[-1].replace(".bundle", "").replace(".framework", ""): x.get("Authorization")
               for k, x in cl.items() if k.startswith("p") and isinstance(x, dict) and "Authorization" in x}
        if "Routine" in svc:
            on = sorted(n for n, x in svc.items() if x in (2, 4) and n not in ("FindMyDevice", "Routine"))
            out.append(("ip_sigloc", "yes" if svc["Routine"] == 1 else "no", "Significant Locations " + ("off" if svc["Routine"] == 1 else "on")
                        + (f"; other system services on: {', '.join(on)}" if on else "; other location system services off (Find My kept)")))
    saf = _get(b, "Library/Preferences/com.apple.mobilesafari.plist", "AppDomain-com.apple.mobilesafari") or {}
    if "WBSPrivacyProxyAvailabilityServiceStatus" in saf:
        active = saf.get("WBSPrivacyProxyAvailabilityActiveOnDefaultNetwork") or saf.get("WBSPrivacyProxyAvailabilitySubscriberTier")
        out.append(("ip_relay~", "info", "iCloud Private Relay " + ("active" if active else "not active (off, or no iCloud+); your Tailscale + NextDNS covers DNS, not your IP")))
    if _rb(eus, "allowLockdownMode") is not None:
        out.append(("ip_lockdown~", "info", "Lockdown Mode " + ("on" if _rb(eus, "allowLockdownMode") else "off") + " (only needed if you might be personally targeted)"))
    kb = _get(b, "Library/Preferences/com.apple.keyboard.preferences.plist") or {}
    kbs = kb.get("KeyboardsCurrentAndNext") or []
    if kbs:
        third = [k for k in kbs if isinstance(k, str) and "@" not in k and not k.startswith(("emoji", "dictation"))]
        if third:
            out.append(("ip_keyboards~", "info", f"{len(third)} third-party keyboard(s): {', '.join(third)}; check Allow Full Access for each"))
        else:
            out.append(("ip_keyboards", "yes", f"only Apple keyboards ({len(kbs)})"))
    for row in out:
        print("\t".join(row))
    for row in permissions(b):
        print("\t".join(row))

# Per-app permissions from the phone's own permission database (TCC.db), opened in memory.
# auth_value: 0 denied, 1 unknown, 2 allowed, 3 limited (e.g. only selected photos). Local Network isn't kept here.
TCC_NAMES = {"kTCCServicePhotos": "Photos", "kTCCServicePhotosAdd": "Photos (add only)", "kTCCServiceAddressBook": "Contacts",
             "kTCCServiceCalendar": "Calendars", "kTCCServiceReminders": "Reminders", "kTCCServiceMicrophone": "Microphone",
             "kTCCServiceCamera": "Camera", "kTCCServiceBluetoothAlways": "Bluetooth", "kTCCServiceBluetoothPeripheral": "Bluetooth",
             "kTCCServiceMotion": "Motion & Fitness", "kTCCServiceMediaLibrary": "Media & Apple Music",
             "kTCCServiceSpeechRecognition": "Speech Recognition", "kTCCServiceWillow": "Home", "kTCCServiceFocusStatus": "Focus",
             "kTCCServiceUserTracking": "Tracking", "kTCCServiceFaceID": "Face ID", "kTCCServiceNearbyInteraction": "Nearby Interaction",
             "kTCCServiceExposureNotification": "Exposure Notifications", "kTCCServiceKeyboardNetwork": "Keyboard full access",
             "kTCCServicePasteboard": "Paste from other apps", "kTCCServiceSiri": "Siri & Shortcuts", "kTCCServiceUbiquity": "iCloud documents",
             "kTCCServiceHealthAccessReminder": "Health (has access)", "kTCCServiceLiverpool": "iCloud sync",
             "kTCCServiceWebKitIntelligentTrackingPrevention": "⚠ Cross-website tracking allowed"}

def permissions(b):
    try:
        return _permissions(b)
    except Exception as e:                          # never let this part hide the other answers
        return [("perm~", "info", f"per-app permissions couldn't be read ({type(e).__name__}); check them on the phone")]

def _permissions(b):
    import sqlite3, tempfile, shutil
    try:
        data = b.extract_file_as_bytes("Library/TCC/TCC.db", domain_like="HomeDomain")
    except Exception:
        return [("perm~", "info", "per-app permissions aren't in this backup")]
    try:
        wal = b.extract_file_as_bytes("Library/TCC/TCC.db-wal", domain_like="HomeDomain")
    except Exception:
        wal = None
    # The database is in WAL mode: recent changes sit in TCC.db-wal. SQLite needs both as files to merge them,
    # so they go into a private folder (700) for the moment it takes, and are deleted right after.
    d = tempfile.mkdtemp(prefix="veil-")
    try:
        with open(os.path.join(d, "TCC.db"), "wb") as f: f.write(data)
        if wal:
            with open(os.path.join(d, "TCC.db-wal"), "wb") as f: f.write(wal)
        con = sqlite3.connect(os.path.join(d, "TCC.db"))
        cols = [r[1] for r in con.execute("PRAGMA table_info(access)")]
        if "auth_value" in cols:
            rows = con.execute("SELECT service, client, auth_value FROM access WHERE auth_value IN (2, 3)").fetchall()
        elif "allowed" in cols:
            rows = [(sv, c, 2) for sv, c in con.execute("SELECT service, client FROM access WHERE allowed = 1")]
        else:
            rows = None
        con.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)
    if rows is None:
        return [("perm~", "info", "per-app permissions: unknown database layout on this iOS")]
    by = {}
    for svc, client, v in rows:
        if client.startswith("com.apple."):
            continue                                # Apple's own apps
        by.setdefault(TCC_NAMES.get(svc, svc.replace("kTCCService", "")), set()).add(client + (" (limited)" if v == 3 else ""))
    return [("perm", name, ", ".join(sorted(apps))) for name, apps in sorted(by.items())]

if __name__ == "__main__":
    {"discover": discover, "check": check}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
