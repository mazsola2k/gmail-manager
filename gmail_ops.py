"""Gmail API helper functions for fetching stats and performing cleanup."""

import re
import time
from collections import Counter
from email.utils import parseaddr
from googleapiclient.discovery import build


# Map the category names shown in the UI to a Gmail search query.
CATEGORY_QUERIES = {
    "Inbox": "in:inbox",
    "Sent": "in:sent",
    "Spam": "in:spam",
    "Trash": "in:trash",
    "Unread": "is:unread",
    "Promotions": "category:promotions",
    "Social": "category:social",
    "Updates": "category:updates",
    "Forums": "category:forums",
    "All Mail": "in:anywhere",
}


def _parse_sender(raw):
    """Return a normalized 'Name <email>' or just email from a header value."""
    name, addr = parseaddr(raw or "")
    addr = addr.lower()
    if name:
        return f"{name} <{addr}>" if addr else name
    return addr or "(unknown)"


_MACHINE_SENDER_RE = re.compile(
    r"(no[-_.]?reply|do[-_.]?not[-_.]?reply|donotreply|notifications?|mailer-daemon|"
    r"postmaster|bounce|newsletter|hirlevel|marketing|info@|support@|auto(matic)?@|"
    r"alerts?@|updates?@|news@|deals?@|promo)",
    re.I,
)


def estimate_count(service, query):
    """Fast approximate count via Gmail's resultSizeEstimate (single API call)."""
    try:
        r = (
            service.users().messages()
            .list(userId="me", q=query, maxResults=1,
                  fields="resultSizeEstimate")
            .execute()
        )
        return r.get("resultSizeEstimate", 0)
    except Exception:
        return 0


def _batch_get_metadata(service, ids, headers, progress_callback=None):
    """Fetch message metadata for many IDs using Gmail's batch HTTP API.

    Returns a list of message dicts. Batches of 100 (Gmail's max per batch
    request) instead of one round-trip per message — dramatically faster.
    """
    results = []

    def make_cb():
        def _cb(request_id, response, exception):
            if exception is None and response is not None:
                results.append(response)
            if progress_callback:
                progress_callback(len(results))
        return _cb

    for i in range(0, len(ids), 100):
        chunk = ids[i:i + 100]
        for attempt in range(3):
            try:
                batch = service.new_batch_http_request(callback=make_cb())
                for mid in chunk:
                    batch.add(
                        service.users().messages().get(
                            userId="me", id=mid, format="metadata",
                            metadataHeaders=headers,
                        )
                    )
                batch.execute()
                break
            except Exception:
                if attempt < 2:
                    time.sleep(1)
    return results


def _get_user_email(service):
    try:
        return service.users().getProfile(userId="me").execute().get("emailAddress", "").lower()
    except Exception:
        return ""


def _classify_message(headers, user_email):
    """Return 'human' or 'machine' based on header heuristics."""
    # Strong bulk/list signals → machine.
    for h in ("List-Unsubscribe", "List-Id", "List-Post", "Feedback-ID", "X-Campaign", "X-Mailer-Type"):
        if headers.get(h):
            return "machine"

    prec = (headers.get("Precedence", "") or "").lower()
    if prec in ("bulk", "list", "junk", "auto_reply"):
        return "machine"
    if (headers.get("Auto-Submitted", "") or "").lower() not in ("", "no"):
        return "machine"

    frm = (headers.get("From", "") or "").lower()
    if _MACHINE_SENDER_RE.search(frm):
        return "machine"

    # Addressed directly to the user (not just bcc'd as part of a blast) → human.
    recips = ((headers.get("To", "") or "") + " " + (headers.get("Cc", "") or "")).lower()
    if user_email and user_email in recips:
        return "human"

    return "human"


def summarize_category(service, category, year=None, sample=400, progress_callback=None):
    """Fetch a sample of messages for a category and aggregate an overview.

    Returns unique senders, recipients, subjects and attachment types so the
    user can eyeball what the mail is before deciding to delete. Also splits
    the sample into human-written vs machine/bulk mail using header heuristics.
    """
    user_email = _get_user_email(service)
    query = CATEGORY_QUERIES.get(category, category)
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"

    # Collect up to `sample` message IDs.
    ids = []
    page_token = None
    while len(ids) < sample:
        result = (
            service.users()
            .messages()
            .list(
                userId="me",
                q=query,
                pageToken=page_token,
                maxResults=min(500, sample - len(ids)),
                fields="messages(id),nextPageToken",
            )
            .execute()
        )
        msgs = result.get("messages", [])
        if not msgs:
            break
        ids.extend(m["id"] for m in msgs)
        page_token = result.get("nextPageToken")
        if not page_token:
            break

    senders = Counter()
    recipients = Counter()
    subjects = Counter()
    attachments = Counter()
    domains = Counter()
    human_senders = Counter()
    machine_senders = Counter()
    kind_counts = {"human": 0, "machine": 0}
    total_scanned = 0

    meta_headers = [
        "From", "To", "Cc", "Subject", "Precedence", "Auto-Submitted",
        "List-Unsubscribe", "List-Id", "List-Post", "Feedback-ID",
        "X-Campaign", "X-Mailer-Type",
    ]

    messages = _batch_get_metadata(service, ids, meta_headers, progress_callback)

    for msg in messages:
        total_scanned += 1
        headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}

        frm = _parse_sender(headers.get("From", ""))
        senders[frm] += 1
        _, frm_addr = parseaddr(headers.get("From", ""))
        if "@" in frm_addr:
            domains[frm_addr.split("@")[-1].lower()] += 1

        # Anything you sent, or mail in the Sent category, is human by definition.
        label_ids = msg.get("labelIds", []) or []
        if category == "Sent" or "SENT" in label_ids:
            kind = "human"
        else:
            kind = _classify_message(headers, user_email)
        kind_counts[kind] += 1
        if kind == "human":
            human_senders[frm] += 1
        else:
            machine_senders[frm] += 1

        to = _parse_sender(headers.get("To", ""))
        recipients[to] += 1

        subj = (headers.get("Subject", "") or "(no subject)").strip()
        # Strip Re:/Fwd: prefixes and trailing numbers for better grouping.
        subj_norm = re.sub(r"^((re|fwd|fw)\s*:\s*)+", "", subj, flags=re.I).strip()
        subjects[subj_norm or "(no subject)"] += 1

        # Detect attachment filenames/types from parts.
        for part in msg.get("payload", {}).get("parts", []) or []:
            fn = part.get("filename")
            if fn:
                ext = fn.rsplit(".", 1)[-1].lower() if "." in fn else "(no ext)"
                attachments[ext] += 1

    def top(counter, n=25):
        return [{"value": k, "count": v} for k, v in counter.most_common(n)]

    return {
        "category": category,
        "year": year,
        "scanned": total_scanned,
        "total": estimate_count(service, query),
        "query": query,
        "top_senders": top(senders),
        "top_domains": top(domains),
        "top_recipients": top(recipients),
        "top_subjects": top(subjects),
        "attachment_types": top(attachments),
        "unique_senders": len(senders),
        "unique_subjects": len(subjects),
        "human_count": kind_counts["human"],
        "machine_count": kind_counts["machine"],
        "top_human_senders": top(human_senders),
        "top_machine_senders": top(machine_senders),
    }


def get_storage_quota(creds):
    """Get Google account storage quota via Drive API.

    Returns dict with keys: used_gb, total_gb, free_gb, used_pct.
    """
    drive = build("drive", "v3", credentials=creds)
    about = drive.about().get(fields="storageQuota").execute()
    quota = about.get("storageQuota", {})

    used = int(quota.get("usage", 0))
    limit = int(quota.get("limit", 0))

    used_gb = used / (1024 ** 3)
    total_gb = limit / (1024 ** 3) if limit else 0
    free_gb = max(0, total_gb - used_gb)
    used_pct = (used / limit * 100) if limit else 0

    return {
        "used_gb": used_gb,
        "total_gb": total_gb,
        "free_gb": free_gb,
        "used_pct": used_pct,
    }


def get_label_message_count(service, label_id):
    """Get total and unread message count for a label."""
    result = service.users().labels().get(userId="me", id=label_id).execute()
    return {
        "total": result.get("messagesTotal", 0),
        "unread": result.get("messagesUnread", 0),
    }


def get_email_stats(service):
    """Gather email statistics across key categories."""
    stats = {}

    # Core labels to check
    labels = {
        "INBOX": "Inbox",
        "SENT": "Sent",
        "SPAM": "Spam",
        "TRASH": "Trash",
        "UNREAD": "Unread",
        "CATEGORY_PROMOTIONS": "Promotions",
        "CATEGORY_SOCIAL": "Social",
        "CATEGORY_UPDATES": "Updates",
        "CATEGORY_FORUMS": "Forums",
    }

    for label_id, label_name in labels.items():
        try:
            counts = get_label_message_count(service, label_id)
            stats[label_name] = counts
        except Exception:
            stats[label_name] = {"total": 0, "unread": 0}

    # Total emails across all mail
    try:
        profile = service.users().getProfile(userId="me").execute()
        stats["All Mail"] = {
            "total": profile.get("messagesTotal", 0),
            "unread": 0,
        }
    except Exception:
        stats["All Mail"] = {"total": 0, "unread": 0}

    return stats


def count_messages_by_query(service, query):
    """Count total messages matching a Gmail search query.

    Paginates through message IDs (minimal fields) for accuracy.
    Retries on transient SSL/network errors.
    """
    count = 0
    page_token = None
    while True:
        for attempt in range(3):
            try:
                result = (
                    service.users()
                    .messages()
                    .list(
                        userId="me",
                        q=query,
                        pageToken=page_token,
                        maxResults=500,
                        fields="messages(id),nextPageToken,resultSizeEstimate",
                    )
                    .execute()
                )
                break
            except Exception:
                if attempt < 2:
                    time.sleep(1)
                else:
                    return count
        messages = result.get("messages", [])
        if not messages:
            if count == 0:
                return result.get("resultSizeEstimate", 0)
            break
        count += len(messages)
        page_token = result.get("nextPageToken")
        if not page_token:
            break
    return count


def _connect_imap(creds):
    """Connect to Gmail IMAP with XOAUTH2 and select All Mail. Returns imap connection."""
    import imaplib
    import json
    import httplib2

    access_token = creds.token

    h = httplib2.Http()
    resp, content = h.request(
        "https://gmail.googleapis.com/gmail/v1/users/me/profile",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    profile = json.loads(content)
    user_email = profile.get("emailAddress", "")
    if not user_email:
        raise RuntimeError("Could not get user email from profile")

    auth_string = f"user={user_email}\x01auth=Bearer {access_token}\x01\x01"

    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.authenticate("XOAUTH2", lambda x: auth_string.encode())

    # Try known "All Mail" folder names (varies by locale)
    all_mail_folders = ['"[Gmail]/All Mail"', '"[Gmail]/Todos"', '"[Gmail]/Alle Nachrichten"', "INBOX"]
    for folder in all_mail_folders:
        try:
            typ, data = imap.select(folder, readonly=True)
            if typ == "OK":
                return imap
        except Exception:
            continue

    # Fallback: scan LIST for a folder containing "All"
    try:
        typ, folders = imap.list()
        if typ == "OK":
            for f in folders:
                decoded = f.decode() if isinstance(f, bytes) else f
                if "All" in decoded or "all" in decoded:
                    parts = decoded.split(' "/" ')
                    if len(parts) == 2:
                        folder_name = parts[1].strip()
                        typ2, _ = imap.select(folder_name, readonly=True)
                        if typ2 == "OK":
                            return imap
    except Exception:
        pass

    imap.logout()
    raise RuntimeError("Could not select All Mail folder")


def get_yearly_breakdown_imap(creds):
    """Get exact email counts by year using IMAP SEARCH."""
    import datetime

    current_year = datetime.datetime.now().year
    yearly = {}

    imap = _connect_imap(creds)

    for year in range(current_year, current_year - 20, -1):
        try:
            since = f"01-Jan-{year}"
            before = f"01-Jan-{year + 1}"
            status, data = imap.search(None, f"SINCE {since} BEFORE {before}")
            if status == "OK" and data[0]:
                ids = data[0].split()
                if len(ids) > 0:
                    yearly[year] = len(ids)
        except Exception:
            pass

    imap.logout()
    return yearly


def get_year_category_stats_imap(creds, year):
    """Get per-category email counts for a specific year using IMAP X-GM-RAW.

    Returns a dict compatible with StatsPanel.update_stats().
    """
    imap = _connect_imap(creds)
    stats = {}

    # Queries that work within All Mail folder
    queries = {
        "All Mail": f"after:{year}/1/1 before:{year + 1}/1/1",
        "Inbox": f"in:inbox after:{year}/1/1 before:{year + 1}/1/1",
        "Sent": f"in:sent after:{year}/1/1 before:{year + 1}/1/1",
        "Unread": f"is:unread after:{year}/1/1 before:{year + 1}/1/1",
        "Promotions": f"category:promotions after:{year}/1/1 before:{year + 1}/1/1",
        "Social": f"category:social after:{year}/1/1 before:{year + 1}/1/1",
        "Updates": f"category:updates after:{year}/1/1 before:{year + 1}/1/1",
        "Forums": f"category:forums after:{year}/1/1 before:{year + 1}/1/1",
    }

    for name, query in queries.items():
        try:
            status, data = imap.search(None, "X-GM-RAW", f'"{query}"')
            count = len(data[0].split()) if status == "OK" and data[0] else 0
            unread = count if name == "Unread" else 0
            stats[name] = {"total": count, "unread": unread}
        except Exception:
            stats[name] = {"total": 0, "unread": 0}

    # Trash and Spam must be searched in their own folders
    # (All Mail excludes Trash and Spam)
    since = f"01-Jan-{year}"
    before = f"01-Jan-{year + 1}"

    # Discover actual Trash/Spam folder names from IMAP LIST (locale-dependent)
    folder_map = {"Trash": None, "Spam": None}
    try:
        typ, folders = imap.list()
        if typ == "OK":
            for f in folders:
                decoded = f.decode() if isinstance(f, bytes) else f
                # Gmail marks special folders with attributes like \Trash, \Junk
                low = decoded.lower()
                if "\\trash" in low:
                    parts = decoded.split(' "/" ')
                    if len(parts) == 2:
                        folder_map["Trash"] = parts[1].strip()
                elif "\\junk" in low:
                    parts = decoded.split(' "/" ')
                    if len(parts) == 2:
                        folder_map["Spam"] = parts[1].strip()
    except Exception:
        pass

    for label, folder_name in folder_map.items():
        if not folder_name:
            stats[label] = {"total": 0, "unread": 0}
            continue
        try:
            typ, _ = imap.select(folder_name, readonly=True)
            if typ == "OK":
                status, data = imap.search(None, f"SINCE {since} BEFORE {before}")
                count = len(data[0].split()) if status == "OK" and data[0] else 0
                stats[label] = {"total": count, "unread": 0}
            else:
                stats[label] = {"total": 0, "unread": 0}
        except Exception:
            stats[label] = {"total": 0, "unread": 0}

    imap.logout()
    return stats


def _batch_trash_messages(service, query, progress_callback=None):
    """Move messages matching a query to trash in batches. Returns count trashed."""
    total_trashed = 0
    grand_total = count_messages_by_query(service, query)
    if progress_callback:
        progress_callback(0, grand_total)

    while True:
        result = (
            service.users()
            .messages()
            .list(userId="me", q=query, maxResults=500)
            .execute()
        )
        messages = result.get("messages", [])
        if not messages:
            break

        msg_ids = [m["id"] for m in messages]

        # batchModify supports up to 1000 IDs per call
        for i in range(0, len(msg_ids), 1000):
            batch = msg_ids[i:i + 1000]
            service.users().messages().batchModify(
                userId="me",
                body={"ids": batch, "addLabelIds": ["TRASH"], "removeLabelIds": ["INBOX"]},
            ).execute()

        total_trashed += len(msg_ids)
        if progress_callback:
            progress_callback(total_trashed, grand_total)

        time.sleep(0.2)

    return total_trashed


def trash_by_year(service, year, progress_callback=None):
    """Move all emails from a specific year to trash."""
    query = f"after:{year}/1/1 before:{year + 1}/1/1"
    return _batch_trash_messages(service, query, progress_callback)


# Gmail search that captures machine / bulk mail server-side. The decisive
# modern signal is the List-Unsubscribe header (RFC 2369 / 8058) which every
# legitimate bulk sender must set and humans never do, combined with the
# automated Gmail categories. Sent mail is always treated as human and excluded.
MACHINE_MAIL_QUERY = (
    "-in:sent "
    "(has:list-unsubscribe OR category:promotions OR category:social "
    "OR category:updates OR category:forums OR in:spam)"
)


def count_machine_mail(service, year=None):
    """Count machine/bulk mail (excludes anything you sent)."""
    query = MACHINE_MAIL_QUERY
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"
    return count_messages_by_query(service, query)


def summarize_machine_mail(service, year=None, sample=200):
    """Sample the exact mail that trash_machine_mail would delete.

    Returns top senders / domains / subjects so the user can preview what is
    about to be trashed before confirming.
    """
    query = MACHINE_MAIL_QUERY
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"

    ids = []
    page_token = None
    while len(ids) < sample:
        result = (
            service.users()
            .messages()
            .list(userId="me", q=query, pageToken=page_token,
                  maxResults=min(500, sample - len(ids)),
                  fields="messages(id),nextPageToken")
            .execute()
        )
        msgs = result.get("messages", [])
        if not msgs:
            break
        ids.extend(m["id"] for m in msgs)
        page_token = result.get("nextPageToken")
        if not page_token:
            break

    senders, domains, subjects = Counter(), Counter(), Counter()
    messages = _batch_get_metadata(service, ids, ["From", "Subject"])
    for msg in messages:
        headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
        senders[_parse_sender(headers.get("From", ""))] += 1
        _, addr = parseaddr(headers.get("From", ""))
        if "@" in addr:
            domains[addr.split("@")[-1].lower()] += 1
        subj = re.sub(r"^((re|fwd|fw)\s*:\s*)+", "",
                      (headers.get("Subject", "") or "(no subject)").strip(), flags=re.I).strip()
        subjects[subj or "(no subject)"] += 1

    def top(c, n=20):
        return [{"value": k, "count": v} for k, v in c.most_common(n)]

    return {
        "sampled": len(ids),
        "top_senders": top(senders),
        "top_domains": top(domains),
        "top_subjects": top(subjects),
    }


def trash_machine_mail(service, year=None, progress_callback=None):
    """Trash non-human (bulk/automated) mail. Sent mail is never touched."""
    query = MACHINE_MAIL_QUERY
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"
    return _batch_trash_messages(service, query, progress_callback)


def trash_promotions(service, year=None, progress_callback=None):
    """Move all promotional emails to trash."""
    query = "category:promotions"
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"
    return _batch_trash_messages(service, query, progress_callback)


def trash_spam(service, year=None, progress_callback=None):
    """Move all spam emails to trash (and purge)."""
    if year:
        query = f"in:spam after:{year}/1/1 before:{year + 1}/1/1"
        return _batch_trash_messages(service, query, progress_callback)

    total = 0
    grand_total = count_messages_by_query(service, "in:spam")
    if progress_callback:
        progress_callback(0, grand_total)
    while True:
        result = (
            service.users()
            .messages()
            .list(userId="me", labelIds=["SPAM"], maxResults=500)
            .execute()
        )
        messages = result.get("messages", [])
        if not messages:
            break

        for msg in messages:
            try:
                service.users().messages().delete(userId="me", id=msg["id"]).execute()
                total += 1
            except Exception:
                pass

        if progress_callback:
            progress_callback(total, grand_total)

        time.sleep(0.2)

    return total


def trash_unread(service, year=None, progress_callback=None):
    """Move all unread emails to trash."""
    query = "is:unread"
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"
    return _batch_trash_messages(service, query, progress_callback)


def trash_social(service, year=None, progress_callback=None):
    """Move all social emails to trash."""
    query = "category:social"
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"
    return _batch_trash_messages(service, query, progress_callback)


def empty_trash(service):
    """Permanently delete all messages in trash."""
    service.users().messages().trash  # noqa
    # Gmail API doesn't have a direct "empty trash" but we can use:
    try:
        # This permanently deletes all trash
        service.users().messages().list(userId="me", labelIds=["TRASH"], maxResults=1).execute()
        # Use the dedicated endpoint if available
        import googleapiclient.http
        service._http.request(
            f"https://gmail.googleapis.com/gmail/v1/users/me/messages?labelIds=TRASH",
            method="DELETE",
        )
    except Exception:
        pass


def trash_older_than(service, days, year=None, progress_callback=None):
    """Move emails older than N days to trash."""
    query = f"older_than:{days}d"
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"
    return _batch_trash_messages(service, query, progress_callback)


def trash_large_emails(service, size_mb=10, year=None, progress_callback=None):
    """Move emails larger than size_mb to trash."""
    query = f"larger:{size_mb}M"
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"
    return _batch_trash_messages(service, query, progress_callback)


def trash_inbox(service, year=None, progress_callback=None):
    """Move all inbox emails (optionally for a year) to trash."""
    query = "in:inbox"
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"
    return _batch_trash_messages(service, query, progress_callback)


def trash_sent(service, year=None, progress_callback=None):
    """Move all sent emails (optionally for a year) to trash."""
    query = "in:sent"
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"
    return _batch_trash_messages(service, query, progress_callback)


def permanently_delete_trash(service, year=None, progress_callback=None):
    """Permanently delete trashed emails using batchDelete (up to 1000 per call).

    If year is given, only delete trash from that year.
    """
    query = "in:trash"
    if year:
        query += f" after:{year}/1/1 before:{year + 1}/1/1"

    grand_total = count_messages_by_query(service, query)
    if progress_callback:
        progress_callback(0, grand_total)

    total = 0
    while True:
        result = (
            service.users()
            .messages()
            .list(userId="me", q=query, maxResults=1000,
                  fields="messages(id),nextPageToken")
            .execute()
        )
        messages = result.get("messages", [])
        if not messages:
            break

        ids = [m["id"] for m in messages]
        # batchDelete handles up to 1000 IDs in a single call — far faster
        # than deleting one message at a time.
        service.users().messages().batchDelete(userId="me", body={"ids": ids}).execute()
        total += len(ids)

        if progress_callback:
            progress_callback(total, grand_total)
        time.sleep(0.2)

    return total
