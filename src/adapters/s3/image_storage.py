"""Keeps the images on any S3-compatible server."""

import asyncio
import json
from typing import TYPE_CHECKING

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from src.domain.ports.image_storage import ImageStorage

if TYPE_CHECKING:
    from types_boto3_s3 import S3Client


class S3ImageStorage(ImageStorage):
    """boto3 blocks, so every call runs in a thread. Creating the client opens no connection."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        public_url: str,
        region: str,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
    ) -> None:
        self._bucket = bucket
        self._public_url = f"{public_url.rstrip('/')}/{bucket}/"
        self._client: S3Client = boto3.session.Session().client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            config=Config(
                signature_version="s3v4",
                # http://server/bucket/key, because http://bucket.server/key needs its own DNS.
                s3={"addressing_style": "path"},
                connect_timeout=5,
                read_timeout=20,
                retries={"mode": "standard", "total_max_attempts": 3},
                # The checksums boto3 adds by default are unknown to some servers.
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    async def upload(self, key: str, content: bytes) -> None:
        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self._bucket,
            Key=key,
            Body=content,
            ContentType="image/webp",
            # A key never changes content, so browsers can keep the image.
            CacheControl="public, max-age=31536000, immutable",
        )

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=key)

    async def delete_prefix(self, prefix: str) -> None:
        if not prefix.strip("/") or not prefix.endswith("/"):
            raise ValueError(f"Refused to delete {prefix!r}: it would match too many images")
        await asyncio.to_thread(self._delete_prefix, prefix)

    def _delete_prefix(self, prefix: str) -> None:
        pages = self._client.get_paginator("list_objects_v2").paginate(
            Bucket=self._bucket, Prefix=prefix
        )
        # One by one: servers disagree on the checksum that deleting a batch requires.
        for key in [item["Key"] for page in pages for item in page.get("Contents", [])]:
            self._client.delete_object(Bucket=self._bucket, Key=key)

    def public_url(self, key: str) -> str:
        return self._public_url + key

    async def create_bucket(self) -> None:
        """Creates the bucket if it is missing, and lets everyone read the images it contains."""
        await asyncio.to_thread(self._create_bucket)

    def _create_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                raise
            self._client.create_bucket(Bucket=self._bucket)
        self._client.put_bucket_policy(Bucket=self._bucket, Policy=json.dumps(self._policy()))

    def _policy(self) -> dict[str, object]:
        # Reading one object is allowed, listing the bucket is not: the keys cannot be guessed.
        return {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": "*",
                    "Action": ["s3:GetObject"],
                    "Resource": [f"arn:aws:s3:::{self._bucket}/*"],
                }
            ],
        }
