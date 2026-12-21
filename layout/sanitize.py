"""Rewrite absolute host paths in klt JSON envelopes to portable ones.

Mechanical prefix substitution only; no value is changed otherwise.
  <repo root>/...  -> repo-relative
  <PDK_ROOT>/...   -> $PDK_ROOT/...
  every prefix in $SANITIZE_EXTRA_PDK_ROOTS (space-separated) -> $PDK_ROOT/... as well:
  the same PDK under another root, as a batch runner reports it
usage: python3 -I layout/sanitize.py REPO_ROOT PDK_ROOT FILE...
"""
import json
import os
import sys


def fix(v, repo, pdks):
    if isinstance(v, str):
        if v.startswith(repo + "/"):
            return v[len(repo) + 1:]
        for pdk in pdks:
            if v.startswith(pdk + "/"):
                return "$PDK_ROOT/" + v[len(pdk) + 1:]
        return v
    if isinstance(v, list):
        return [fix(x, repo, pdks) for x in v]
    if isinstance(v, dict):
        return {k: fix(x, repo, pdks) for k, x in v.items()}
    return v


repo = sys.argv[1].rstrip("/")
pdks = [sys.argv[2].rstrip("/")] + [p.rstrip("/") for p in os.environ.get("SANITIZE_EXTRA_PDK_ROOTS", "").split()]
for path in sys.argv[3:]:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(fix(doc, repo, pdks), f, indent=2)
        f.write("\n")
