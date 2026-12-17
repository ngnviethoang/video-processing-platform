"""Validate MediaConvert outputs and build CloudFront playback URLs."""

from datetime import datetime, timezone
from decimal import Decimal
import os

import boto3

AWS_REGION = os.environ.get("AWS_REGION", "ap-southeast-1")
MEDIACONVERT_ENDPOINT = os.environ.get(
    "MEDIACONVERT_ENDPOINT",
    f"https://mediaconvert.{AWS_REGION}.amazonaws.com",
)
DYNAMODB_TABLE_NAME = os.environ["DYNAMODB_TABLE_NAME"]

dynamodb_resource = boto3.resource("dynamodb")
table = dynamodb_resource.Table(DYNAMODB_TABLE_NAME)
mediaconvert_client = boto3.client(
    "mediaconvert",
    region_name=AWS_REGION,
    endpoint_url=MEDIACONVERT_ENDPOINT,
)


def _from_dynamodb(value: object) -> object:
    """Convert DynamoDB Decimal values back to int or float for JSON serialization."""
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, dict):
        return {k: _from_dynamodb(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamodb(item) for item in value]
    return value


def _s3_to_cloudfront_url(s3_uri: str, dest_bucket: str, cloudfront_domain: str) -> str:
    """Convert s3://<dest_bucket>/<key> into https://<cloudfront_domain>/<key>."""
    prefix = f"s3://{dest_bucket}/"
    if s3_uri.startswith(prefix):
        key = s3_uri[len(prefix):]
        return f"https://{cloudfront_domain}/{key}"
    return s3_uri


def lambda_handler(event: dict, context: object) -> dict:
    """Merge DynamoDB job record with MediaConvert outputGroupDetails and playback URLs."""
    guid = event["guid"]
    db_item = _from_dynamodb(table.get_item(Key={"guid": guid}).get("Item", {}))
    if not db_item:
        raise KeyError(f"Job record not found in DynamoDB for guid={guid}")

    dest_bucket = db_item["destBucket"]
    cloudfront_domain = db_item["cloudFront"]
    output_groups = event.get("outputGroupDetails") or []

    if not output_groups and event.get("encodeJobId"):
        job = mediaconvert_client.get_job(Id=event["encodeJobId"])["Job"]
        output_groups = job.get("OutputGroupDetails", [])

    playlists = []
    for group in output_groups:
        for path in group.get("playlistFilePaths", []):
            playlists.append(path)

    hls_playlist = playlists[0] if playlists else ""
    hls_url = (
        _s3_to_cloudfront_url(hls_playlist, dest_bucket, cloudfront_domain)
        if hls_playlist
        else ""
    )

    result = dict(db_item)
    result.update(
        {
            "guid": guid,
            "encodeJobId": event.get("encodeJobId") or db_item.get("encodeJobId", ""),
            "hlsPlaylist": hls_playlist,
            "hlsUrl": hls_url,
            "outputPlaylists": playlists,
            "workflowStatus": "Complete",
            "endTime": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    )
    return result
