"""Tag source video object in S3 for Glacier/Deep Archive lifecycle archiving."""

import boto3

s3_client = boto3.client("s3")
ALLOWED_ARCHIVE_TAGS = {"GLACIER", "DEEP_ARCHIVE"}


def lambda_handler(event: dict, context: object) -> dict:
    """Apply the archive=<tier> S3 object tag when archiveSource is enabled."""
    archive_tier = str(event.get("archiveSource", "DISABLED")).upper()
    if archive_tier not in ALLOWED_ARCHIVE_TAGS:
        return dict(event)

    src_bucket = event["srcBucket"]
    src_video = event["srcVideo"]

    s3_client.put_object_tagging(
        Bucket=src_bucket,
        Key=src_video,
        Tagging={
            "TagSet": [
                {"Key": "archive", "Value": archive_tier},
            ]
        },
    )

    result = dict(event)
    result["archiveTagged"] = archive_tier
    return result
