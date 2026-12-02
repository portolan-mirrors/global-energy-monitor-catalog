#!/usr/bin/env python3
"""Delete published objects that this checkout no longer produces.

    python3 tools/prune_bucket.py            # dry run: what would be deleted
    python3 tools/prune_bucket.py --confirm  # delete them

``publish.py`` and ``upload_data.py`` never delete, by design: an upload that
can also remove things is an upload that can empty a public bucket by accident.
So removing an object is a separate, explicit act, and this is the tool for it.

It is needed when a file is renamed, when a collection moves to a different
path, or when a collection is withdrawn. Nothing else removes the old object,
and a reader who has the old URL keeps getting stale data from it.

What it does:

1. Builds the set of keys this checkout produces, from the same two walks the
   two upload scripts use. One walk over ``publish_dir`` and one over
   ``data_dir``, with the same filters.
2. Lists every object under ``write_prefix``.
3. Deletes the listed objects that the checkout does not produce.

Two guards. It refuses when the listing comes back empty while the checkout
produces files, because that means the listing failed rather than that the
bucket is empty. It also refuses when the extras outnumber the keys the
checkout produces, unless ``--force`` is given, because that is the shape of a
misconfigured prefix rather than a rename.

Run it after a publish, never before one. Deleting first leaves the catalog
broken for as long as the upload takes.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from publish import (  # noqa: E402
    aws_session,
    collect_uploads,
    load_config,
    split_s3_uri,
    unedited_sentinels,
)
from upload_data import collect_data_uploads  # noqa: E402

BATCH = 1000  # the S3 DeleteObjects limit


def expected_keys(config: dict[str, str]) -> set[str]:
    """Every key the two upload scripts would write from this checkout."""
    keys = {u.key for u in collect_uploads(config)}
    try:
        keys |= {u.key for u in collect_data_uploads(config)}
    except SystemExit:
        # No data_dir configured. The catalog walk still stands on its own.
        pass
    return keys


def remote_keys(bucket: str, prefix: str, config: dict[str, str]) -> set[str] | None:
    """Every key under the prefix, or None when the listing fails."""
    try:
        client = aws_session(config).client("s3", endpoint_url=config.get("endpoint_url") or None)
        keys: set[str] = set()
        for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                keys.add(obj["Key"])
        return keys
    except ImportError:
        print("boto3 is required. Run: pip install boto3", file=sys.stderr)
        return None
    except Exception as exc:  # noqa: BLE001 - any failure means "unknown"
        print(f"could not list s3://{bucket}/{prefix}: {exc}", file=sys.stderr)
        return None


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Delete published objects this checkout no longer produces.",
        epilog="Dry run by default.",
    )
    ap.add_argument("--confirm", action="store_true", help="actually delete")
    ap.add_argument("--force", action="store_true",
                    help="delete even when the extras outnumber the kept keys")
    args = ap.parse_args()

    config = load_config()
    stale = unedited_sentinels(config)
    if stale:
        print("catalog.publish.yaml still carries template values:")
        for value in stale:
            print(f"  {value}")
        return 1

    bucket, prefix = split_s3_uri(config["write_prefix"])
    keep = expected_keys(config)
    found = remote_keys(bucket, prefix, config)
    if found is None:
        return 1

    if not found and keep:
        print(f"the listing of s3://{bucket}/{prefix} came back empty while this "
              f"checkout produces {len(keep)} file(s).", file=sys.stderr)
        print("that is a failed listing, not an empty bucket. nothing deleted.",
              file=sys.stderr)
        return 1

    extra = sorted(found - keep)
    print(f"target:   s3://{bucket}/{prefix}")
    print(f"checkout: {len(keep)} file(s)")
    print(f"bucket:   {len(found)} object(s)")
    print(f"extra:    {len(extra)} object(s) the checkout does not produce")

    if not extra:
        print("nothing to delete")
        return 0

    for key in extra[:40]:
        print(f"  would delete  {key}")
    if len(extra) > 40:
        print(f"  ... and {len(extra) - 40} more")

    if len(extra) > len(keep) and not args.force:
        print("\nthe extras outnumber the files this checkout produces.",
              file=sys.stderr)
        print("that is the shape of a wrong prefix, not a rename. "
              "re-run with --force if it is really what you want.", file=sys.stderr)
        return 1

    if not args.confirm:
        print("\ndry run. re-run with --confirm to delete.")
        return 0

    client = aws_session(config).client("s3", endpoint_url=config.get("endpoint_url") or None)
    failed: list[str] = []
    for start in range(0, len(extra), BATCH):
        chunk = extra[start:start + BATCH]
        result = client.delete_objects(
            Bucket=bucket, Delete={"Objects": [{"Key": k} for k in chunk], "Quiet": True})
        for err in result.get("Errors", []):
            failed.append(f"{err['Key']}: {err.get('Message', err.get('Code', 'failed'))}")
        print(f"deleted {min(start + BATCH, len(extra))} of {len(extra)}", flush=True)

    if failed:
        print(f"\n{len(failed)} object(s) failed to delete:", file=sys.stderr)
        for line in failed:
            print(f"  {line}", file=sys.stderr)
        return 1
    print(f"\ndeleted {len(extra)} object(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
