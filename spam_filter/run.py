"""Move spam/phishing mail from an AOL (or any IMAP) inbox to the junk folder.

HARD RULE: this program never opens, follows, or fetches any link in any email.
It only talks to the IMAP mail server, reads headers/text with BODY.PEEK (so
nothing is marked as read), and moves messages. No web/HTTP code exists here.

Environment variables:
  IMAP_USER       full email address (required)
  IMAP_PASSWORD   AOL *app password*, not your normal password (required)
  IMAP_HOST       default imap.aol.com
  LOOKBACK_DAYS   how many days back to scan the inbox (default 3)
  LOOP_MINUTES    keep running this long, re-checking every CHECK_EVERY minutes (default 0 = once)
  CHECK_EVERY     minutes between checks while looping (default 5)
  DRY_RUN         "1" = only report, don't move anything
  VERBOSE         "1" = print sender/subject/reasons for each flagged email.
                  Leave off on public GitHub Actions logs to keep your mail private.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import email
import imaplib
import os
import re
import sys
import time
from email import policy
from email.utils import getaddresses, parseaddr

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spam_filter.classifier import _domain_matches, classify, decode, load_rules, parse_sender, registered_domain, to_plain  # noqa: E402

MAX_FETCH_BYTES = 2_000_000
JUNK_FALLBACKS = ("Bulk", "Spam", "Junk", "Bulk Mail", "Junk E-mail")


SENT_FALLBACKS = ("Sent", "Sent Items", "Sent Messages", "Sent Mail")


def find_folder(imap: imaplib.IMAP4, flag: str, fallbacks: tuple[str, ...]) -> str | None:
    typ, data = imap.list()
    names = []
    for raw in data or []:
        line = raw.decode(errors="replace") if isinstance(raw, bytes) else str(raw)
        m = re.match(r'\((?P<flags>[^)]*)\) "?[^ ]*"? (?P<name>.+)$', line)
        if not m:
            continue
        name = m.group("name").strip().strip('"')
        if flag in m.group("flags").lower():
            return name
        names.append(name)
    for fb in fallbacks:
        for n in names:
            if n.lower() == fb.lower():
                return n
    return None


def find_junk_folder(imap: imaplib.IMAP4) -> str:
    typ, data = imap.list()
    names = []
    for raw in data or []:
        line = raw.decode(errors="replace") if isinstance(raw, bytes) else str(raw)
        m = re.match(r'\((?P<flags>[^)]*)\) "?[^ ]*"? (?P<name>.+)$', line)
        if not m:
            continue
        name = m.group("name").strip().strip('"')
        if "\\junk" in m.group("flags").lower():
            return name
        names.append(name)
    for fb in JUNK_FALLBACKS:
        for n in names:
            if n.lower() == fb.lower():
                return n
    raise RuntimeError(f"Could not find a junk/spam folder. Folders: {names}")


def quote(folder: str) -> str:
    return '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'


def move(imap: imaplib.IMAP4, uid: bytes, folder: str, can_move: bool) -> None:
    if can_move:
        typ, _ = imap.uid("MOVE", uid, quote(folder))
        if typ == "OK":
            return
    typ, _ = imap.uid("COPY", uid, quote(folder))
    if typ != "OK":
        raise RuntimeError(f"copy failed for uid {uid!r}")
    imap.uid("STORE", uid, "+FLAGS.SILENT", r"(\Deleted)")
    imap.expunge()


def check_credential(label: str, value: str) -> bool:
    """Report typos like an accented 'ą' without ever printing the secret itself."""
    ok = True
    for i, ch in enumerate(value, start=1):
        if not ch.isascii() or ch.isspace():
            shown = "a space" if ch.isspace() else f"'{ch}'"
            print(f"{label} has {shown} at character #{i} (of {len(value)}). "
                  f"Retype it in GitHub secrets using plain letters only.", file=sys.stderr)
            ok = False
    return ok


def fetch_header_fields(imap: imaplib.IMAP4, folder: str, criteria: list[str], fields: str) -> list[bytes]:
    """Read only the named header fields of matching messages, read-only (nothing changes)."""
    typ, _ = imap.select(quote(folder), readonly=True)
    if typ != "OK":
        return []
    typ, data = imap.uid("SEARCH", None, *criteria)
    uids = data[0].split() if typ == "OK" and data and data[0] else []
    out: list[bytes] = []
    for i in range(0, len(uids), 300):
        typ, data = imap.uid("FETCH", b",".join(uids[i:i + 300]), f"(BODY.PEEK[HEADER.FIELDS ({fields})])")
        out += [item[1] for item in data or [] if isinstance(item, tuple)]
    return out


def imap_date(days_ago: int) -> str:
    return (dt.date.today() - dt.timedelta(days=days_ago)).strftime("%d-%b-%Y")


def learn(imap: imaplib.IMAP4, rules: dict, user: str, junk: str) -> None:
    """Learn from the mailbox itself. Prints counts only, never addresses."""
    def addresses(raw_headers: list[bytes], *names: str) -> list[str]:
        found = []
        for raw in raw_headers:
            msg = email.message_from_bytes(raw, policy=policy.compat32)
            values = [v for n in names for v in msg.get_all(n, [])]
            if names == ("From",):
                found += [parse_sender(v)[1].lower() for v in values if "@" in parse_sender(v)[1]]
                continue
            for _, a in getaddresses([decode(v) for v in values]):
                if "@" in a:
                    found.append(a.lower())
        return found

    # 1. Everyone you've emailed in the last 2 years is trusted.
    sent = find_folder(imap, "\\sent", SENT_FALLBACKS)
    trusted = set(addresses(fetch_header_fields(imap, sent, ["SINCE", imap_date(730)], "TO CC"), "To", "Cc")) if sent else set()
    trusted.discard(user.lower())

    # 2. Domains that have reached your inbox before (older than 2 weeks) are familiar.
    old = addresses(fetch_header_fields(imap, "INBOX", ["SINCE", imap_date(730), "BEFORE", imap_date(14)], "FROM"), "From")
    familiar = {registered_domain(a.split("@")[1]) for a in old} | {registered_domain(a.split("@")[1]) for a in trusted}

    # 3. Domains sitting in your Junk folder (junked by you, AOL or this filter) get blocked,
    #    except mail providers and anyone you've emailed.
    junked = addresses(fetch_header_fields(imap, junk, ["SINCE", imap_date(90)], "FROM"), "From")
    trusted_domains = {registered_domain(a.split("@")[1]) for a in trusted}
    learned = {
        registered_domain(a.split("@")[1]) for a in junked
        if not _domain_matches(a.split("@")[1], rules.get("trusted_isp_domains", []) + rules.get("allowlist_domains", []))
    } - trusted_domains

    rules["_trusted_senders"] = trusted
    rules["_familiar_domains"] = familiar
    rules["_learned_junk_domains"] = learned
    rules["_self_address"] = user
    print(f"Learned: {len(trusted)} people you've emailed, {len(familiar)} familiar domains, "
          f"{len(learned)} junk domains.")


STATE_FILE = os.environ.get("STATE_FILE", ".spam_state/state.json")


def fingerprint(value: str) -> str:
    """One-way fingerprint so saved state never contains real addresses or message ids."""
    return hashlib.sha256(value.strip().lower().encode()).hexdigest()[:32]


def load_state() -> dict:
    try:
        with open(STATE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return {"moved": set(data.get("moved", [])), "rescued": set(data.get("rescued", []))}
    except (OSError, ValueError):
        return {"moved": set(), "rescued": set()}


def save_state(state: dict) -> None:
    os.makedirs(os.path.dirname(STATE_FILE) or ".", exist_ok=True)
    moved = sorted(state["moved"])[-20000:]
    with open(STATE_FILE, "w", encoding="utf-8") as fh:
        json.dump({"moved": moved, "rescued": sorted(state["rescued"])}, fh)


def scan(imap: imaplib.IMAP4, rules: dict, junk: str, days: int, dry: bool, verbose: bool,
         state: dict | None = None) -> None:
    state = state if state is not None else {"moved": set(), "rescued": set()}
    threshold = int(rules.get("threshold", 6))
    can_move = "MOVE" in imap.capabilities
    imap.select("INBOX")
    typ, data = imap.uid("SEARCH", None, "SINCE", imap_date(days))
    uids = data[0].split() if typ == "OK" and data and data[0] else []

    # Fetch in batches: one round-trip per batch instead of two per email.
    sizes: dict[bytes, int] = {}
    for i in range(0, len(uids), 200):
        typ, data = imap.uid("FETCH", b",".join(uids[i:i + 200]), "(UID RFC822.SIZE)")
        for line in data or []:
            line = line if isinstance(line, bytes) else (line[0] if isinstance(line, tuple) else b"")
            m = re.search(rb"UID (\d+)", line)
            n = re.search(rb"RFC822\.SIZE (\d+)", line)
            if m and n:
                sizes[m.group(1)] = int(n.group(1))

    small = [u for u in uids if sizes.get(u, 0) <= MAX_FETCH_BYTES]
    large = [u for u in uids if sizes.get(u, 0) > MAX_FETCH_BYTES]
    scanned = 0
    spam_uids: list[bytes] = []
    for group, part, batch in ((small, "BODY.PEEK[]", 25), (large, "BODY.PEEK[HEADER]", 100)):
        for i in range(0, len(group), batch):
            typ, data = imap.uid("FETCH", b",".join(group[i:i + batch]), f"(UID {part})")
            for item in data or []:
                if not isinstance(item, tuple):
                    continue
                m = re.search(rb"UID (\d+)", item[0])
                if not m:
                    continue
                msg = email.message_from_bytes(item[1], policy=policy.compat32)
                scanned += 1
                sender = parse_sender(msg.get("From"))[1]
                msg_fp = fingerprint(msg.get("Message-ID") or "")
                sender_fp = fingerprint(sender) if sender else ""
                # Domains on the blocklist (added because you flagged them) override any rescue.
                dom = sender.rpartition("@")[2].lower()
                blocked = bool(dom) and _domain_matches(dom, rules.get("blocklist_domains", []))
                # You dragged this email back out of Junk: leave that email where it is.
                if msg.get("Message-ID") and msg_fp in state["moved"] and not blocked:
                    if sender_fp and sender_fp not in state["rescued"]:
                        state["rescued"].add(sender_fp)
                        print("  rescued by you: that email stays put; sender gets a strong credit")
                    continue
                verdict = classify(msg, rules)
                # A sender you rescued before gets a strong credit, not immunity: enough to protect
                # real mail (Amazon scored 6-7), not enough to wave through blatant spam (13+).
                if sender_fp and sender_fp in state["rescued"] and not blocked:
                    verdict.add(-8, "you rescued mail from this sender before")
                if not verdict.is_spam(threshold):
                    continue
                spam_uids.append(m.group(1))
                if msg.get("Message-ID") and not dry:
                    state["moved"].add(msg_fp)
                # Spam sender domains only (never subjects or legit mail), so
                # the public log shows what was caught without exposing your mail.
                print(f"  junk [{verdict.score:>2}] {sender.rpartition('@')[2] or '?'}")
                if verbose:
                    print(f"[{verdict.score}] {decode(msg.get('From'))} | {decode(msg.get('Subject'))}")
                    for r in verdict.reasons:
                        print(f"      {r}")

    if not dry:
        for i in range(0, len(spam_uids), 100):
            move(imap, b",".join(spam_uids[i:i + 100]), junk, can_move)

    action = "would move" if dry else "moved"
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%H:%M UTC")
    print(f"[{stamp}] Scanned {scanned} inbox emails from the last {days} days; {action} {len(spam_uids)} to '{junk}'.")


def restore(imap: imaplib.IMAP4, junk: str, domains: list[str], days: int, dry: bool) -> int:
    """Move mail from the given sender domains out of Junk and back to the Inbox.

    Only moves messages between folders; never opens anything inside them.
    Prints counts per domain only.
    """
    typ, _ = imap.select(quote(junk), readonly=dry)
    if typ != "OK":
        print(f"Could not open the '{junk}' folder.", file=sys.stderr)
        return 1
    typ, data = imap.uid("SEARCH", None, "SINCE", imap_date(days))
    uids = data[0].split() if typ == "OK" and data and data[0] else []
    wanted = [d.strip().lower() for d in domains if d.strip()]
    hits: dict[str, list[bytes]] = {d: [] for d in wanted}
    for i in range(0, len(uids), 300):
        typ, data = imap.uid("FETCH", b",".join(uids[i:i + 300]), "(UID BODY.PEEK[HEADER.FIELDS (FROM)])")
        for item in data or []:
            if not isinstance(item, tuple):
                continue
            m = re.search(rb"UID (\d+)", item[0])
            sender = parse_sender(email.message_from_bytes(item[1], policy=policy.compat32).get("From"))[1].lower()
            dom = sender.rpartition("@")[2]
            for d in wanted:
                if m and dom and _domain_matches(dom, [d]):
                    hits[d].append(m.group(1))
    can_move = "MOVE" in imap.capabilities
    for d, found in hits.items():
        if not dry:
            for i in range(0, len(found), 100):
                move(imap, b",".join(found[i:i + 100]), "INBOX", can_move)
        print(f"{'Would move' if dry else 'Moved'} {len(found)} email(s) from {d} out of '{junk}' back to the Inbox.")
    return 0


def find_by_name(imap: imaplib.IMAP4, rules: dict, terms: list[str], days: int) -> None:
    """Diagnostic: where are emails whose sender NAME mentions one of `terms`, and how do they score?
    Prints folder, score and sender domain only; real (allowlisted) domains are not printed."""
    typ, data = imap.list()
    folders = []
    for raw in data or []:
        line = raw.decode(errors="replace") if isinstance(raw, bytes) else str(raw)
        m = re.match(r'\((?P<flags>[^)]*)\) "?[^ ]*"? (?P<name>.+)$', line)
        if m and "\\noselect" not in m.group("flags").lower():
            folders.append(m.group("name").strip().strip('"'))
    terms = [t.strip().lower() for t in terms if t.strip()]
    for folder in folders:
        typ, _ = imap.select(quote(folder), readonly=True)
        if typ != "OK":
            continue
        typ, data = imap.uid("SEARCH", None, "SINCE", imap_date(days))
        uids = data[0].split() if typ == "OK" and data and data[0] else []
        found = []
        for i in range(0, len(uids), 200):
            typ, data = imap.uid("FETCH", b",".join(uids[i:i + 200]), "(BODY.PEEK[HEADER])")
            for item in data or []:
                if not isinstance(item, tuple):
                    continue
                msg = email.message_from_bytes(item[1], policy=policy.compat32)
                name, addr, _ = parse_sender(msg.get("From"))
                plain = (to_plain(name) + " | " + to_plain(decode(msg.get("Subject")))).lower()
                dom = addr.rpartition("@")[2].lower()
                if any(t in plain or t in plain.replace(" ", "") or (("." in t) and dom.endswith(t)) for t in terms):
                    v = classify(msg, rules)
                    shown = "(official domain, allowlisted)" if v.allowlisted else dom
                    where = "name" if any(t in to_plain(name).lower().replace(" ", "") or t in to_plain(name).lower() for t in terms) else "subject only"
                    found.append(f"score {v.score:>3}  {shown}  (match in {where})")
        print(f"[{folder}] {len(uids)} emails in last {days} days; {len(found)} with that sender name")
        for f in sorted(set(found)):
            print(f"    {sum(1 for x in found if x == f)}x {f}")


def main() -> int:
    user = (os.environ.get("IMAP_USER") or "").strip()
    password = (os.environ.get("IMAP_PASSWORD") or "").strip()
    if not user or not password:
        print("AOL_EMAIL and AOL_APP_PASSWORD secrets must be set.", file=sys.stderr)
        return 2
    password = password.replace(" ", "")  # AOL shows app passwords in groups of 4
    if not (check_credential("AOL_EMAIL", user) & check_credential("AOL_APP_PASSWORD", password)):
        return 2
    host = os.environ.get("IMAP_HOST", "imap.aol.com")
    days = int(os.environ.get("LOOKBACK_DAYS", "3"))
    dry = os.environ.get("DRY_RUN") == "1"
    verbose = os.environ.get("VERBOSE") == "1"
    find_names = [t for t in (os.environ.get("FIND_SENDER_NAMES") or "").split(",") if t.strip()]
    if find_names:
        imap = imaplib.IMAP4_SSL(host)
        imap.login(user, password)
        try:
            rules = load_rules()
            learn(imap, rules, user, find_junk_folder(imap))
            find_by_name(imap, rules, find_names, days)
            return 0
        finally:
            try:
                imap.logout()
            except Exception:
                pass
    restore_domains = [d for d in (os.environ.get("RESTORE_DOMAINS") or "").split(",") if d.strip()]
    if restore_domains:
        imap = imaplib.IMAP4_SSL(host)
        imap.login(user, password)
        try:
            return restore(imap, find_junk_folder(imap), restore_domains, days, dry)
        finally:
            try:
                imap.logout()
            except Exception:
                pass
    loop_minutes = float(os.environ.get("LOOP_MINUTES", "0") or 0)
    check_every = float(os.environ.get("CHECK_EVERY", "5") or 5)
    deadline = time.monotonic() + loop_minutes * 60
    learned_at = -1e9
    rules = load_rules()
    state = load_state()

    while True:
        try:
            imap = imaplib.IMAP4_SSL(host)
            imap.login(user, password)
            try:
                junk = find_junk_folder(imap)
                if time.monotonic() - learned_at > 3600:  # re-learn hourly
                    learn(imap, rules, user, junk)
                    learned_at = time.monotonic()
                scan(imap, rules, junk, days, dry, verbose, state)
                if not dry:
                    save_state(state)
            finally:
                try:
                    imap.logout()
                except Exception:
                    pass
        except Exception as exc:  # keep looping through network hiccups
            if loop_minutes <= 0:
                raise
            print(f"Check failed ({type(exc).__name__}); retrying next round.", file=sys.stderr)
        if time.monotonic() + check_every * 60 > deadline:
            return 0
        time.sleep(check_every * 60)


if __name__ == "__main__":
    sys.exit(main())
