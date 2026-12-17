"""Validate S3 ingest input and merge workflow defaults or metadata JSON overrides."""

import json
import os

import boto3

s3_client = boto3.client("s3")


def _parse_bool(value: object, default: bool = False) -> bool:
    """Convert env string or JSON value to bool."""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"true", "1", "yes"}


def _load_metadata_file(bucket: str, key: str) -> dict:
    """Fetch and parse a JSON metadata file from S3."""
    response = s3_client.get_object(Bucket=bucket, Key=key)
    raw_body = response["Body"].read().decode("utf-8")
    parsed = json.loads(raw_body)
    if not isinstance(parsed, dict):
        raise ValueError(f"Metadata file s3://{bucket}/{key} must contain a JSON object.")
    return parsed


def lambda_handler(event: dict, context: object) -> dict:
    """Validate source video existence and enrich workflow configuration."""
    src_bucket = event.get("srcBucket") or os.environ["SRC_BUCKET"]
    src_key = event.get("srcVideo", "")
    if not src_key:
        raise ValueError("Missing required field 'srcVideo' in event.")

    workflow_trigger = event.get("workflowTrigger") or os.environ.get("WORKFLOW_TRIGGER", "VideoFile")
    metadata_overrides: dict = {}

    if src_key.lower().endswith(".json") or workflow_trigger == "MetadataFile":
        metadata_overrides = _load_metadata_file(src_bucket, src_key)
        src_video = metadata_overrides.get("srcVideo")
        if not src_video:
            raise ValueError(f"Metadata file s3://{src_bucket}/{src_key} is missing 'srcVideo'.")
        metadata_file = src_key
    else:
        src_video = src_key
        metadata_file = None

    head = s3_client.head_object(Bucket=src_bucket, Key=src_video)

    result = dict(event)
    result.update(
        {
            "srcBucket": src_bucket,
            "srcVideo": src_video,
            "srcVideoSize": head["ContentLength"],
            "destBucket": metadata_overrides.get("destBucket")
            or event.get("destBucket")
            or os.environ["DEST_BUCKET"],
            "cloudFront": metadata_overrides.get("cloudFront")
            or event.get("cloudFront")
            or os.environ["CLOUDFRONT_DOMAIN"],
            "archiveSource": metadata_overrides.get("archiveSource")
            or event.get("archiveSource")
            or os.environ.get("ARCHIVE_SOURCE", "DISABLED"),
            "frameCapture": _parse_bool(
                metadata_overrides.get("frameCapture", event.get("frameCapture")),
                default=_parse_bool(os.environ.get("FRAME_CAPTURE", "false")),
            ),
            "enableSns": _parse_bool(
                metadata_overrides.get("enableSns", event.get("enableSns")),
                default=_parse_bool(os.environ.get("ENABLE_SNS", "true")),
            ),
            "enableSqs": _parse_bool(
                metadata_overrides.get("enableSqs", event.get("enableSqs")),
                default=_parse_bool(os.environ.get("ENABLE_SQS", "true")),
            ),
            "enableMediaPackage": _parse_bool(
                metadata_overrides.get("enableMediaPackage", event.get("enableMediaPackage")),
                default=_parse_bool(os.environ.get("ENABLE_MEDIA_PACKAGE", "false")),
            ),
            "workflowName": event.get("workflowName") or os.environ.get("WORKFLOW_NAME", "vod-dev"),
            "workflowTrigger": workflow_trigger,
            "workflowStatus": event.get("workflowStatus") or "Ingest",
        }
    )

    if metadata_file:
        result["srcMetadataFile"] = metadata_file
    if "jobTemplate" in metadata_overrides:
        result["jobTemplate"] = metadata_overrides["jobTemplate"]
    if "inputRotate" in metadata_overrides:
        result["inputRotate"] = metadata_overrides["inputRotate"]

    return result
