"""Private, content-addressed reference objects. Never serve a bucket or directory."""

import hashlib
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path

from ..config import STORE

KEY = re.compile(r"(?:sealed/)?(original|thumbnail|model|orthophoto)/([0-9a-f]{64})\Z")


class ObjectStore:
    def __init__(self, root=None, bucket=None, client=None):
        self.root = Path(root or STORE / "reference").resolve()
        self.bucket = bucket
        if bucket and not client:
            import boto3

            endpoint = os.getenv("REFERENCE_S3_ENDPOINT") or None
            if endpoint and not endpoint.startswith("https://"):
                raise ValueError("Use an HTTPS S3 endpoint")
            client = boto3.client("s3", endpoint_url=endpoint)
        self.client = client

    def path(self, key):
        if not KEY.fullmatch(key):
            raise ValueError("Invalid object key")
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Invalid object path")
        return path

    def put(self, kind, blob):
        key = kind + "/" + hashlib.sha256(blob).hexdigest()
        path = self.path(key)
        if self.bucket:
            self.client.put_object(
                Bucket=self.bucket,
                Key="reference/" + key,
                Body=blob,
                ServerSideEncryption="AES256",
                ContentType="application/octet-stream",
            )
        else:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if not path.is_file():
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as fp:
                    fp.write(blob)
                try:
                    os.replace(fp.name, path)
                finally:
                    Path(fp.name).unlink(missing_ok=True)
        return key

    def get(self, key, *, limit=None):
        path = self.path(key)
        if self.bucket:
            body = self.client.get_object(Bucket=self.bucket, Key="reference/" + key)[
                "Body"
            ]
            try:
                blob = body.read(limit + 1) if limit else body.read()
            finally:
                body.close()
        else:
            if limit and path.stat().st_size > limit:
                raise ValueError("Oversize object")
            blob = path.read_bytes()
        if limit and len(blob) > limit:
            raise ValueError("Oversize object")
        if key.rsplit("/", 1)[1] != hashlib.sha256(blob).hexdigest():
            raise ValueError("Stored object failed integrity check")
        return blob

    def delete(self, key):
        path = self.path(key)
        if self.bucket:
            self.client.delete_object(Bucket=self.bucket, Key="reference/" + key)
        else:
            path.unlink(missing_ok=True)


@lru_cache(maxsize=1)
def objects():
    return ObjectStore(bucket=os.getenv("REFERENCE_S3_BUCKET"))
