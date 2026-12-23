"""The drawing files themselves: where each one is stored.

No database and no network here: server.py passes rows in.
"""
from __future__ import annotations

import hashlib


def new_object_key(company_id: str, project_id: str, filename: str, seed: str, data: bytes) -> str:
    """The object-store key for one VERSION of one FILE.

    `seed` says which file (its Dropbox path, or a fresh id for an upload);
    the bytes say which version. The name alone did neither: A/plan.pdf and
    B/plan.pdf were one object. The `{company}/{project}/` prefix and the
    filename at the end are kept, because the project purge sweeps the first
    and a row with no name is named from the last.

    Rows written before this keep the key they store; nothing is moved."""
    which = hashlib.sha1(str(seed).encode("utf-8")).hexdigest()[:16]
    version = hashlib.sha256(data).hexdigest()[:16]
    return f"{company_id}/{project_id}/f/{which}-{version}/{filename}"
