"""Add or update a book in books.csv from a GitHub issue made with the "Add or update a book" form.
The issue body comes in the ISSUE_BODY environment variable (never through the shell)."""
import csv, os, re, sys, unicodedata

body = os.environ.get("ISSUE_BODY", "")
fields = {}
for m in re.finditer(r"^###\s+(.+?)\s*\n+(.*?)(?=\n###\s|\Z)", body, re.S | re.M):
    v = m.group(2).strip()
    fields[m.group(1).strip().lower()] = "" if v == "_No response_" else v
title, author = fields.get("title", ""), fields.get("author", "")
if not title:
    print("no title in the issue"); sys.exit(1)
STATUS = {"want to read": "want", "got it (on my shelf)": "owned", "reading": "reading", "read": "read", "did not finish": "dnf", "not interested": "no", "remove from my lists": "remove"}
status = STATUS.get(fields.get("status", "").lower(), "want")
rating = re.sub(r"[^0-5.]", "", fields.get("rating", "").split(" ")[0]) if fields.get("rating", "").strip() not in ("", "None") else ""
fold = lambda s: re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()).strip()

COLS = ["title", "author", "status", "rating", "started", "finished", "current_page", "pages", "isbn", "notes"]
rows = list(csv.DictReader(open("books.csv", encoding="utf-8-sig"))) if os.path.exists("books.csv") else []
hit = next((r for r in rows if fold(r["title"]) == fold(title) and (not author or fold(r["author"]) == fold(author))), None)
if status == "remove":
    rows = [r for r in rows if r is not hit]
    print("removed", title)
else:
    new = {"title": title, "author": author, "status": status, "rating": rating, "started": fields.get("started", ""), "finished": fields.get("finished", ""),
           "current_page": fields.get("current page", ""), "isbn": fields.get("isbn (optional)", ""), "notes": fields.get("notes", "")}
    if hit:
        for k, v in new.items():
            if v: hit[k] = v
        print("updated", title)
    else:
        rows.append({k: new.get(k, "") for k in COLS})
        print("added", title)
with open("books.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
