"""READ ONLY. List the file rows that store one object between them.

Before per-file keys, a file was stored as `{company}/{project}/{filename}`, so
two files of one name on a job (two Dropbox folders, or a sync and an upload)
are two rows over ONE object: each opens whatever was written last. This prints
those groups. It writes nothing.

`DIFFERENT` = the rows recorded different content (Dropbox hash or size), so at
least one of them opens the wrong drawing now. `same` = the recorded content
matches, so both probably open the right one.

    MONGO_URL=... DB_NAME=... python backend/scripts/list_files_sharing_one_stored_copy.py

Fixing a group is a person's job: delete both on the Files screen and add them
again (for Dropbox files, delete both rows and press Sync).
"""
import os
import sys


def groups(rows):
    """[(r2_key, rows)] for every key more than one row stores."""
    by_key = {}
    for r in rows:
        if r.get("r2_key"):
            by_key.setdefault(r["r2_key"], []).append(r)
    return sorted((k, v) for k, v in by_key.items() if len(v) > 1)


def verdict(rows):
    seen = {(r.get("dropbox_content_hash") or None, r.get("size")) for r in rows}
    hashes = {h for h, _ in seen if h}
    sizes = {s for _, s in seen if s}
    return "DIFFERENT" if len(hashes) > 1 or len(sizes) > 1 else "same"


def main():
    from pymongo import MongoClient
    url, name = os.environ.get("MONGO_URL"), os.environ.get("DB_NAME")
    if not (url and name):
        sys.exit("set MONGO_URL and DB_NAME")
    db = MongoClient(url)[name]
    rows = db.project_files.find(
        {"is_deleted": {"$ne": True}},
        {"company_id": 1, "project_id": 1, "name": 1, "r2_key": 1, "dropbox_path": 1,
         "source": 1, "size": 1, "dropbox_content_hash": 1})
    found = groups(rows)
    for key, members in found:
        first = members[0]
        print(f"\n{verdict(members)}  company={first.get('company_id')} "
              f"project={first.get('project_id')} key={key}")
        for r in members:
            print(f"    file={r['_id']} name={r.get('name')!r} path={r.get('dropbox_path')!r} "
                  f"source={r.get('source')} size={r.get('size')}")
    bad = sum(1 for _, m in found if verdict(m) == "DIFFERENT")
    print(f"\n{len(found)} stored objects are shared by more than one row; {bad} of them DIFFERENT.")


if __name__ == "__main__":
    main()
