# veil

A privacy review for your Mac, phone and accounts, in the terminal, like [Mole](https://github.com/tw93/mole) is for cleaning.

- **Offline:** no network calls, no AI, no telemetry. It reads settings and answers questions, and nothing leaves the Mac. The one exception you start yourself: `veil update` runs Homebrew, `mas` and Apple's `softwareupdate`, which go online.
- **Read-only until you approve:** it changes nothing except in `veil fix` and `veil clean --apply`, and only what you approved after seeing the exact command and its undo.
- **Answers stay local:** they are kept in `~/.config/veil/` (mode 700 / 600). Nothing about the answers goes into this repo.

## Install

macOS only. Needs nothing beyond what macOS ships (bash 3.2, `python3` from the Command Line Tools for the Python helpers).

```
git clone <this repo's URL> ~/veil
chmod +x ~/veil/veil
echo 'alias veil=~/veil/veil' >> ~/.zshrc && source ~/.zshrc
```

## Use

| Command | What it does |
|---|---|
| `veil` | **interactive menu, like `mo`**: your last scan and what's due at the top, then Scan, Fix everything, Do it all, App permissions, iPhone, your checklists, Clean up, Update and Report. ↑↓ or j/k to move, Enter to run, a number to jump, q to quit; any key returns to the menu |
| `veil scan` | checks this Mac: FileVault, firewall + stealth mode, SIP, Gatekeeper, automatic security updates, password after sleep, analytics and crash sharing with Apple, personalised ads, Siri recordings, AirDrop, iCloud Desktop & Documents, code folders inside a synced cloud folder, AirPlay Receiver, apps listening on the network (Apple's device sync/Handoff and Tailscale are expected), Remote Login, secret files readable by others (ssh, cloud CLIs, git/npm/pypi credentials, your own folders), ssh keys without a passphrase (security-key handles are fine), password-like lines in shell history (counted, never shown), helpers that can see traffic or the screen (Proxyman, Zoom, remote-desktop tools), things that start by themselves, who answers your DNS, Tailscale |
| `veil list` | the checklists: built-in `iphone` (answered from its backup where it can be), and your own |
| `veil <checklist>` | what no program can read (iOS lets no app read its privacy settings), as one to-do list with where to change each; then one question: all done? (`--each` goes one by one, `--all` lists every item) |
| `veil new <name>` | starts your own checklist in `~/.config/veil/checklists/` (stays on your Mac, never in this repo) |
| `veil subs` | your subscriptions (`~/.config/veil/subscriptions.txt`, one per line: `name \| what data it holds`): still used, and is the data it holds only what it needs |
| `veil fix` | **detect → dry run → approve → fix → verify**, for everything the scan found (see *veil fix* below) |
| `veil fix --unkeep` | lists what you chose to keep as it is, and forgets it so veil asks again |
| `veil fix --dry-run` | stops after the dry run: every change as the exact command, and its undo. Nothing is changed |
| `veil fix <what> …` | the same for some checks only: a check id (`firewall`, `history`, `claude_browser`…) or a group: `updates`, `analytics`, `sharing`, `icloud`, `perms`, `mail`, `claude` |
| `veil clean` | what removed apps left running: launch items whose program or app is gone, privileged helpers nothing starts (dry run) |
| `veil clean <app> …` | everything an app left: the app, its launch items and the programs they start, privileged helpers, drivers, prefpanes, and its files in `~/Library` (dry run). Shows the maker's uninstaller if the app ships one |
| `veil clean … --apply` | asks before each item, stops launch items first, and **moves** (never deletes) each one to `~/.config/veil/removed/<date>/`, with a `restore.sh` that puts it all back |
| `veil all` | **everything in one run**, the `veil fix` pipeline with more in the plan: the Mac's findings, updates (Homebrew, App Store, macOS; checking goes online), Mole's `mo clean`, `mo purge` and `mo installer` (if Mole is installed; Mole asks its own questions), the iPhone read from its backup (if `veil iphone setup` was done), and every checklist with questions due. One dry run, one question, then each item verified. `--dry-run` shows the plan only. `veil checkup` is the same command |
| `veil perms` | every app's access on this Mac, from its own permission databases, grouped by permission; ⚠ marks Screen Recording, Accessibility, Full Disk Access and Input Monitoring. `veil scan` lists those four and lists permissions kept for apps that are gone (they return silently if you reinstall one; `veil fix perms` removes them, using a short-lived empty placeholder with the app's id because macOS's `tccutil` only resets apps it can find) |
| `veil claude discover` | lists which Claude Desktop settings are kept on this Mac (its JSON files and preferences): setting names with on/off and number values, and one-word modes; paths, addresses and ids become `<name>`. Writes `~/.config/veil/claude-discovery.txt` (600) so a setting found there can become a scan check instead of a question. `--deep` also searches the app's local databases (Local Storage, IndexedDB, Session Storage) and session folders for copies of account settings (approval mode, connectors, memory, training…): only matching setting names with true/false, numbers or one-word values, counted per file; plus whether a login item or launch agent starts Claude |
| `veil claude` | Claude Desktop settings that live only in your Claude account (connector tool permissions, signed-in devices, chat search and training), as a checklist. The ones Claude keeps on this Mac are read by `veil scan` instead: browser actions without asking, the skip-all-approvals gate, Claude in Chrome, folders opened to chats from other devices, the approval mode of your sessions and of each scheduled task, memory, and whether Claude opens at login. What's left (connector tool permissions and "Always allow", signed-in devices, chat search and training) lives only in your account |
| `veil fix claude` | the pipeline below for Claude and AI apps: installs the lockdown profile (veil writes and opens it; you click Install), turns off Claude's browser acting without asking and the skip-all-approvals gate, and offers to take back each Mac permission an AI app holds (each one marked *pick*, so you choose) |
| `veil scan --diff` · `veil diff` | what changed since the last scan: checks whose status changed, checks that appeared or went away, and items that came or went in lists (apps with powerful permissions, things that start by themselves, listeners). Every scan keeps a dated copy in `~/.config/veil/scans/` (the newest 24); a plain `veil scan` says when something changed |
| `veil clipboard` | why copying on the iPhone doesn't paste on this Mac (Universal Clipboard): the Apple Account, Handoff, Bluetooth, Wi-Fi, VPN, Personal Hotspot and the services behind it, then a live test that waits 2 minutes for a copy from the phone and says whether it arrived and if it's an image. It reads only the clipboard's change counter and the kinds of data on it, never what's on it. `--no-test` skips the wait; `--restart` restarts the Handoff and clipboard services, after asking |
| `veil update` | Homebrew formulas and apps (including apps that update themselves), App Store apps via `mas`, and macOS: shows what's out of date and asks before each group; macOS updates ask for your password and may restart. `--dry-run` only lists |
| `veil arc` | **Arc → Zen** (8 Dec 2026; Arc shuts down 22 Dec 2026). Zen's own Arc import brings bookmarks, passwords and history but not Spaces, pinned tabs or Favorites. This reads Arc's `StorableSidebar.json` and writes one bookmarks file (default `~/.config/veil/Arc_Spaces_for_Zen.html`, mode 600: not the Desktop, which may sync to iCloud): a folder per Space with its pinned tabs (and their folders) and unpinned tabs, and a Favorites folder. In Zen: Cmd+Shift+O → Import and Backup → Import Bookmarks from HTML; then per Space, open its folder in a Zen workspace and pin the tabs, and make the Favorites Essentials. Delete the file afterwards: it lists the sites you use. `--out FILE`, `--arc-file FILE` (e.g. a backup), `--pinned-only`; env `ARC_SIDEBAR`, `ARC_ZEN_OUT`. Offline; changes nothing in Arc or Zen (`lib/arc_to_zen.py`) |
| `veil arc version` | Arc's and Zen's installed versions (from each app's Info.plist), and whether this Zen can import Arc's Spaces itself (Zen 1.24 or later; `ZEN_ARC_MIN` to change) |
| `veil arc zen` | **How to make Zen match Arc** (8 Dec 2026): Zen's own Arc import has, since 1.24, an option **Spaces and pinned tabs** (Zen's source: `src/zen/migration`). Each Arc Space becomes a Zen space with its name, icon and colour theme, with its pinned tabs and folders; Arc's Favorites become Essentials; Arc's unpinned (Today) tabs are not imported. Steps: quit Arc, Zen: File → Import From Another Browser → Arc, tick only *Spaces and pinned tabs*, import. veil writes nothing into Zen: Zen writes its own format |
| `veil scan` · Zen (8 Dec 2026) | When Zen is installed, the scan also reads its default profile (`lib/arc_zen.py zen-scan`; setting values and counts only, never passwords, sites or history): tracking protection (`browser.contentblocking.category`: Strict ✅, Standard ⚠️), HTTPS-Only (`dom.security.https_only_mode`), DNS over HTTPS (`network.trr.mode`: 2 Increased or 3 Max ✅, off ⚠️), telemetry (Zen turns it off; ❌ if turned back on), Global Privacy Control (`privacy.globalprivacycontrol.enabled`), your local address hidden in video calls (`media.peerconnection.ice.default_address_only`), no connecting ahead of your clicks (`network.prefetch-next`, `network.predictor.enabled` off, `network.dns.disablePrefetch` on), no search suggestions while you type (`browser.search.suggest.enabled`), no offer to save passwords (`signon.rememberSignons`; your password manager keeps them), no saved addresses or cards (`extensions.formautofill.addresses.enabled`, `extensions.formautofill.creditCards.enabled`), sites can't ask for your location or to send notifications (`permissions.default.geo`, `permissions.default.desktop-notification` = 2, block; allow a site by hand), the next site sees only the site you came from (`network.http.referer.XOriginTrimmingPolicy` = 2), no checking in with Mozilla on each network change (`network.captive-portal-service.enabled`, `network.connectivity-service.enabled`; Wi-Fi sign-in pages then don't pop up by themselves), uBlock Origin installed (by its add-on id in `extensions.json`), containers for services that follow you across sites (below), passwords saved in Zen (count; an Arc import copies Arc's), and ℹ️ the add-ons that can read every site. `veil fix zen` sets them through the same detect → dry run → approve → fix → verify: each waits for Zen to quit, keeps the old line for its undo (`zen-pref undo`); DNS over HTTPS is *pick* (Increased mode, so local names still resolve; your own DNS filter would no longer see Zen's lookups); uBlock Origin: veil opens its page on addons.mozilla.org in Zen and waits while you click Add (Zen goes online, veil doesn't; no program can install an add-on for you without changing Zen's app); saved passwords are a note (delete them in Zen once your password manager has them) |
| `veil arc sync` | **Arc and Zen in one run** (after Zen's own import): 1 `check`, 2 `extensions` (asks to open the missing ones' search pages in Zen), 3 `settings` (waits for Zen to quit; also raises `zen.tabs.essentials.max` when Arc's Favorites don't fit: Zen's import stops adding Essentials at that limit, 12 by default), 4 `tabs` (Zen open: unpinned tabs, then the Favorites that aren't Essentials yet, to right-click > Add to Essentials), 5 `check` again (shows Zen's Essentials count and limit). Stops at step 1 if Zen has no spaces yet (run Zen's import first: `veil arc zen`). `-n`: dry run of every step |
| `veil arc check` | After Zen's own import (8 Dec 2026): does Zen match Arc? Reads Arc the way Zen's importer does (`ZenMigrationUtils.parseArcSidebar`: the main sidebar, each Space's pinned tabs from `containerIDs`, folders, split views flattened, Little Arc windows and non-web pages skipped; checked against the sample sidebar in Zen's own test) and Zen's `zen-sessions.jsonlz4` (spaces, tabs with `zenWorkspace` / `pinned` / `zenEssential` / `groupId`, folders; a pinned tab is compared by the URL it resets to). Per Space, matched by name: ✅ or ⚠️ with each missing tab, missing folder, tab in another folder, other icon, other colours (Arc's as hex, read the way Zen's importer does: `arcSpaceTheme`, checked against Zen's test); Favorites vs Essentials; Zen-only spaces and Arc's unpinned tabs as ℹ️. Read-only; Zen as last saved (quit it for the latest). Exit 1 when something differs |
| `veil arc extensions` | Extensions you installed in Arc (each Arc profile's `Extensions/*/manifest.json`, names from `_locales`; themes and Arc's built-ins left out) vs add-ons in Zen (`extensions.json`, ones you installed). Matched by name; each missing one gets an addons.mozilla.org search link, `--open` opens them in Zen. Read-only |
| `veil arc tabs` | Arc's unpinned (Today) tabs, which Zen's import skips, minus any already open or pinned in Zen. Lists them per Space (`-n`: only that), then space by space: you switch Zen to that space with a normal tab selected (with an Essential selected, outside links open in Glance: `zen.glance.open-essential-external-links`), press Enter, and veil runs `open -a Zen <urls>`: Zen opens them itself. `s` skips a space, `q` stops. Writes nothing |
| `veil arc settings` | Arc's default keys (Arc's Keyboard Shortcuts page) where Zen 1.25's differ: ⌘D pins/unpins (Zen ⇧⌘D; clears Firefox's ⌘D bookmark key `addBookmarkAsKb`, the Bookmarks menu still works), and as *pick* ⌃⇧+ / ⌃⇧- add and close split view (Zen ⌥⌘V / ⌥⌘U; may depend on keyboard layout). Keys go in `customKeys.json` (Firefox CustomKeys, what about:keyboard edits); your own keys there are kept. Also ⌃Tab in recently used order like Arc (`browser.ctrlTab.sortByRecentlyUsed` in `prefs.js`). Already the same in Zen: ⌘S, ⌘⌥N, ⇧⌘C, ⌥⇧⌘C, ⇧⌘K, ⌘⌥←/→, ⌥-click split. Dry run, then Enter (all but *pick*) / numbers / a / n; Zen must be quit; backup and `undo.sh` in `~/.config/veil/arc-zen/<time>/`; `prefs.js` and `customKeys.json` keep their permissions (a new file is 600); each change read back ✅/❌. **Look** (8 Dec 2026), each offered only if not already so: frosted-glass sidebar (`zen.theme.acrylic-sidebar`, on in Twilight, off in stable; after a restart), custom colours in the space theme picker (`zen.theme.gradient.show-custom-colors`, to type Arc's colours), address bar in the sidebar with no toolbar above the page (`zen.view.use-single-toolbar`), toolbar hidden in compact mode (`zen.view.compact.hide-toolbar`), and as *pick* rounder corners (`zen.theme.border-radius` 12; Mac default 10-11) and a tighter gap (`zen.theme.content-element-separation` 6; default 8). Not carried over: Arc settings you changed yourself (not read), auto-archive (Zen has none), Notes and Easels |
| `veil arc discover` | (Not needed since Zen 1.24 imports Spaces itself; kept for a Zen whose import lacks it.) To make Zen match Arc exactly (its own workspaces with name, icon and colour, pinned tabs in folders, Essentials), not bookmarks. Zen's storage for these has changed between versions, so this reads how *this* Zen keeps them before anything is written: the field names and types in Arc's `StorableSidebar.json` (Spaces, items), and in Zen's default profile the version, its `zen*` tables in `places.sqlite` (columns, row counts), the shape of `zen*.json[lz4]` and `sessionstore.jsonlz4` (Zen-related paths), and `zen.*` prefs (true/false/numbers only). Never URLs, titles, names or ids. Databases are read from a temp copy; `.jsonlz4` is read in pure Python (no lz4 module). Writes `~/.config/veil/arc-discovery.txt` (600). `--arc-file`, `--zen-dir`; env `ARC_SIDEBAR`, `ZEN_DIR` (`lib/arc_zen.py`). The writing step, `veil arc zen`, is built from its output |
| `veil report` | one screen with the last scan, "no" answers and questions due again; `--json` for a dashboard (below) |
| `veil nudge` | one line if a scan (older than `SCAN_DAYS`, default 30) or checklist questions are due, at most once a day; silent otherwise. Never scans by itself |

`veil scan` also checks that iPhone backups kept on this Mac (Finder) are encrypted, that no Mail rule forwards, redirects or runs a script, and that Mail's Protect Mail Activity is on (read from `LoadRemoteContent-v2` in Mail's group container, a bit field Apple doesn't document: 8 = Protect Mail Activity off, 4 = Block All Remote Content, 1 = Hide IP).

veil asks only about what it can't read. Email account settings (two-factor, sessions, recovery) live on the provider's servers, and a home server's on the server, so veil leaves those out; `veil mail discover` is a one-time helper that lists Mail's privacy settings so the scan can learn where macOS keeps them.

### Containers in Zen for services that follow you

`veil fix zen` gives Google (with YouTube), Meta (Facebook, Instagram, Messenger, Threads), Amazon, Microsoft (Bing, Outlook.com, MSN, LinkedIn) and TikTok a container each, and makes their sites always open in it. Their logins and cookies then stay in that container instead of being shared with every other site; you sign in to each service once more, inside its container. No add-on: Zen 1.25 is Firefox 161, which keeps containers and site assignments in the profile's `containers.json` (version 8: `identities` and `siteAssociations`, read from Firefox's `ContextualIdentityService`) and switches a page to its site's container when `privacy.containers.switchDuringNavigation.enabled` is on (off by default in Firefox 161; Mozilla turned it on by default in Nightly first). Sites match exactly, so `www.` and other subdomains are listed. Sign-in pages (`accounts.google.com`, `login.live.com`) are left out so "Sign in with Google" on other sites keeps working. A site you already put in another container stays there. Waits for Zen to quit; undo (`lib/arc_zen.py zen-containers undo`) puts back the `containers.json` from before and the setting. The list is `lib/zen_containers.conf`; put your own in `~/.config/veil/zen-containers.conf` (same format) to change services or sites. A `containers.json` of another version is left alone (shown as can't tell).

### veil fix

Every finding goes through five steps, in one run and one question:

1. **detect** a fresh scan; it lists what it found.
2. **dry run** each change as the exact command veil will run, and the command that undoes it (or why there is none: deleted secret lines in shell history aren't copied anywhere, and a permission taken back is given again when the app asks). veil's own helpers are described in words: writing the Claude profile, editing one Claude setting. Nothing has been changed yet.
3. **approve** Enter takes every change not marked *pick* (when all are *pick*, it says so and Enter makes none); numbers choose (`1 3 5-7`); `a` takes all, `n` none; `k` and numbers **keep** those as they are: nothing changes on the Mac, they go in `~/.config/veil/kept.tsv`, and the scan shows them as *kept by you* instead of a warning (for an AI app's Accessibility, an ssh key, a helper that starts by itself). `veil fix --unkeep` lists them and forgets them so veil asks again. *Pick* marks changes that are a choice, not a default: a passphrase on an ssh key a program may use, Mac permissions an AI app you use may need, switching off a helper an app uses, moving an unencrypted iPhone backup to the Trash, Mail's undocumented Protect Mail Activity number.
4. **fix** your password once if a change needs an administrator, then each change in order. Output and exit codes go to `~/.config/veil/fixes/<time>/log.txt`; `undo.sh` beside it holds the undo commands, newest first (delete the lines you want to keep, then `bash undo.sh`), with the backups and moved files.
5. **verify** a second scan (saved as the last scan): each change ✅ fixed or ❌ still open, with the reason: the command's error, or what the scan still finds.

What it changes, and how:

| Finding | Command (undo) |
|---|---|
| FileVault off | `sudo fdesetup enable -user <you>`: asks your password, shows a recovery key (`sudo fdesetup disable`) |
| Firewall, stealth mode | `sudo socketfilterfw --setglobalstate on` / `--setstealthmode on` (`off`) |
| Gatekeeper | `sudo spctl --master-enable` (`--master-disable`) |
| Automatic security updates | `sudo defaults write /Library/Preferences/com.apple.SoftwareUpdate CriticalUpdateInstall -bool true` |
| Password after sleep | `sysadminctl -screenLock immediate -password -`: asks your password (the old delay) |
| Analytics, crash data for developers | `sudo defaults write …/DiagnosticMessagesHistory.plist AutoSubmit` / `ThirdPartyDataSubmit -bool false` |
| Personalised ads, Siri recordings, AirDrop | `defaults write` `com.apple.AdLib`, `com.apple.assistant.support` (`Siri Data Sharing Opt-In Status` = 2), `com.apple.sharingd` |
| AirPlay Receiver | `defaults -currentHost write com.apple.controlcenter AirplayRecieverEnabled -bool false` (Apple's spelling), then Control Center restarts |
| Remote Login | `sudo systemsetup -f -setremotelogin off` (`on`) |
| Secret files readable by others | `chmod go-rwx <file>` (`chmod <old mode>`) |
| Secret lines in shell history | deletes only those lines (no undo, on purpose); the temporary copy is written with umask 077, readable only by you |
| ssh key without a passphrase | `ssh-keygen -p -f <key>`, you type it (*pick*) |
| Permissions kept for removed apps | `tccutil reset All <id>` with a short-lived placeholder (see `veil perms`) |
| Left behind by removed apps | stops the launch item and moves each file to `fixes/<time>/moved/` (`mv` back) |
| Helpers that see traffic or the screen | `launchctl disable` (+ `bootout`): stays installed, no longer starts (`enable` + `bootstrap`; *pick*) |
| Unencrypted iPhone backup | moves it to the Trash (*pick*); encrypting needs Finder and the phone |
| Mail: Protect Mail Activity off | quits Mail, clears bit 8 of `LoadRemoteContent-v2`, reopens Mail (*pick*: undocumented) |
| Tailscale DNS off | `tailscale set --accept-dns=true` (`false`) |
| Claude lockdown profile | writes and opens it; you click Install in Device Management (no program can install a profile) |
| Claude's browser without asking, skip-all-approvals gate | quits Claude (like ⌘Q), keeps a copy of `claude_desktop_config.json`, sets `allowAllBrowserActions` / every account's `bypassPermissionsGateByAccount` to false, reopens Claude (undo: the copy) |
| AI apps' Mac permissions | `tccutil reset <service> <app>`, one per permission (*pick*) |

What it can't change is listed after the plan, with why: SIP (Recovery mode only), iCloud Desktop & Documents (no command, and switching it off leaves the files in iCloud), Mail rules and listening apps (only you know which are yours), code folders in a cloud folder (moving them breaks projects), DNS provider (your choice; Tailscale DNS is fixed when that's the cause), Tailscale signed out, programs listed by path in the permission databases, and the checklist questions.

The AirPlay, Siri, analytics, firewall, Remote Login, screen lock and security-update commands are the ones the CIS macOS Benchmark gives for those checks.

### Claude Desktop and other AI apps

`veil scan` also checks:

- **Approval mode** of your Claude sessions from the last 30 days, and of the newest run of each scheduled task, read from the session folders Claude Desktop keeps on this Mac (`lib/claude_sessions.py`; only the mode, the task's name and the memory setting are read). Manual is stored as `default`, the name Anthropic's permission-mode docs give it; `plan` only reads; `acceptEdits`, `auto` and `bypassPermissions` act without asking and are a warning. Memory on/off comes from the newest session.
- **Claude at login**, from macOS's login-items list (`sfltool dumpbtm`, which needs an administrator): read when sudo needs no password at that moment (during `veil all` or `veil fix`), otherwise the last value read, with its date.

- **The Claude lockdown profile:** Anthropic's device policy, installed as a configuration profile, turns off computer use, local MCP servers, extensions, the extension directory and artifact apps. veil reads it from `/Library/Managed Preferences/com.anthropic.claudefordesktop` and names any of the five that isn't off. `veil fix claude` writes the profile to `~/.config/veil/claude-lockdown.mobileconfig` and opens it for you to install; installing it replaces an older copy (same identifier).
- **Mac permissions held by AI apps** (Claude, ChatGPT, Perplexity): Screen Recording, Accessibility, Full Disk Access, Input Monitoring and Automation are a warning; anything else is listed. These AI apps are left out of the general "can see the screen" line so nothing is listed twice.
- **Local MCP servers and extensions** in Claude's config: fine while the profile blocks them, a warning if it doesn't.
- **Browser extensions that talk to an AI app** (their native-messaging hosts in Chrome, Brave, Edge, Arc, Chromium, Vivaldi and Firefox), e.g. Claude in Chrome.

Each scan remembers what it saw (`~/.config/veil/ai-seen.txt`, names only). `veil nudge` then says when the profile is off, or when an AI app gained a permission, an MCP server, an extension or a browser bridge since the last scan.

Approval mode, connector permissions and the rest live in your Claude account, where no program can read them: `veil claude` lists them with where to check each. Settings Claude Desktop keeps on this Mac (`claude_desktop_config.json`, found with `veil claude discover`) are read by `veil scan`. AI apps for the permission checks: Anthropic/Claude, OpenAI/ChatGPT, Perplexity and Raycast.

### iPhone, read from its backup

iOS lets no app read its privacy settings, but an **encrypted** Finder backup holds them. veil can read them there, on this Mac, offline:

```
veil iphone setup       # once: installs the decryption library (iphone_backup_decrypt) into ~/.config/veil/py,
                        # exact versions checked against the hashes in lib/iphone-requirements.txt
veil iphone discover    # unlocks the latest backup with your backup password (not stored), reads Apple's settings files only
```

Files are read into memory; the only thing written is a report (`~/.config/veil/iphone-discovery.txt`, mode 600) with text values hidden. Terminal needs Full Disk Access to see the backup folder. `veil iphone` then answers what the backup proves (analytics, ads, tracking, Siri, ChatGPT, location Always, Significant Locations, lock screen, keyboards) and lists only the rest: Advanced Data Protection, iCloud Backup, Mail and Safari privacy, Stolen Device Protection, Accessories when locked, per-app permissions and Safety Check, which the backup doesn't hold. `veil iphone --list` shows the plain list.

A "yes" answer stays good for 90 days (`VEIL_DAYS`), then the question is asked again.

Statuses: ✅ ok · ⚠️ look at it · ❌ fix it · ℹ️ for information · `·` can't tell (macOS didn't let it read that setting).

## Settings

Optional, in `~/.config/veil/config`:

```
CODE_DIRS="~/Developer ~/Projects"        # must not sit in iCloud/Dropbox/OneDrive/Google Drive (default: ~/Developer ~/Projects ~/code ~/src)
SECRET_DIRS="~/.config/myapp/secrets"     # extra folders whose files must be readable only by you
SCAN_DAYS=30                              # veil nudge reminds you to scan after this many days
```

## Cleaning up

```
veil clean                         # leftovers of apps already removed
veil clean someapp "another app"   # dry run: what each left, with sizes
veil clean someapp --apply         # item by item; run the maker's uninstaller first if it has one
```

- If the app is already gone, give the maker's id that `veil scan` shows instead of the name: `veil clean com.example` finds `com.example.app.helper` and the program it starts.
- Matches by the name you give, the app's bundle id, and (for launch items and helpers only) the maker's id, e.g. `com.example.` for an app's `com.example.app.helper`. Every item says why it matched.
- Never touches `com.apple.*`, refuses names shorter than four letters or as general as `apple`, and asks for your password only for system folders.
- Moving is instant and frees no space; delete the dated folder in `~/.config/veil/removed/` once all is well.
- Drivers, system and network extensions are best removed by the maker's uninstaller; `~/Library/Containers` may need Full Disk Access for Terminal.

## Monthly reminder

No background agent: add this to `~/.zshrc` and the first terminal of the day tells you when a checkup is due (then run `veil all`).

```
~/veil/veil nudge
```

## JSON for a dashboard

`veil report --json` prints ids, statuses, dates and counts only: no titles, details, file paths, key names or subscription names (subscriptions are counted). veil itself sends nothing; whatever reads it (e.g. a dashboard of your own) has to fetch or be handed the output.

```
{"veil":1,"generated":"2026-11-25",
 "scan":{"date":"2026-11-20","age_days":5,"ok":24,"warn":2,"bad":0,"info":1,"na":0,
         "checks":[{"id":"filevault","status":"ok"}, ...]},
 "checklists":[{"name":"iphone","questions":17,"due":0,"no":0,
                "answers":[{"id":"ip_analytics","answer":"yes","date":"2026-11-25"}, ...]}, ...],
 "subscriptions":{"no":0,"due":1},
 "due":0, "scan_due":false}
```

`veil` is the format version; `due` is checklist questions due (never answered, answered no, or a yes older than `VEIL_DAYS`); `scan_due` is true when there's no scan or it's older than `SCAN_DAYS`.

## Adding a check

- A Mac check is one `res <id> <ok|warn|bad|info|na> "<title>" "<detail>" "<fix>"` call in `scan_mac`.
- A checklist question is one line in `checklists/<name>.txt` (built-in) or `~/.config/veil/checklists/<name>.txt` (yours): `id|question (a yes = good)|why it matters|where to change it`. The first line `# title: ...` names it.

Runs on macOS's own bash 3.2.

## CIS references

Checks that match the **CIS Apple macOS 26 Tahoe Benchmark v1.0.0** show its number (`· CIS 2.2.1`), also in `report --json` (`"cis"`), so results line up with Mergen or the macOS Security Compliance Project. The numbers follow Mergen's list of that benchmark; FileVault has no number there, so it has none here. Where veil is more lenient than CIS it says so in the code (AirDrop: CIS wants it off, veil accepts Contacts Only).

For a second opinion twice a year (`veil all` reminds you): [KnockKnock](https://objective-see.org/products/knockknock.html) for everything that starts by itself, and the CIS Level 1 check of the [macOS Security Compliance Project](https://pages.nist.gov/macos_security/) with `--check` only.

## License

MIT (see `LICENSE`), except `lib/arc_zen.py`, which is under the Mozilla Public License 2.0: how it reads Arc's sidebar
(Spaces, pinned tabs, folders, colours) and Zen's session file follows Zen Browser's own code
([zen-browser/desktop](https://github.com/zen-browser/desktop), MPL-2.0), so it keeps that license.

veil is not affiliated with Apple, Anthropic, The Browser Company or Zen. It reads settings these apps keep on your Mac;
when an app changes where or how it keeps them, a check can say "can't tell" until veil is updated.
