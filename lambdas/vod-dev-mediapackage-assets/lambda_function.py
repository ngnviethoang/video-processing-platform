"""Register transcoded HLS/CMAF assets in AWS Elemental MediaPackage VOD."""

import os

import boto3

mp_vod_client = boto3.client("mediapackage-vod")
PACKAGING_GROUP_ID = os.environ.get("MEDIAPACKAGE_PACKAGING_GROUP_ID", "vod-dev-pkg-group")


def lambda_handler(event: dict, context: object) -> dict:
    """Create a MediaPackage VOD asset pointing to the transcoded source manifest."""
    if not event.get("enableMediaPackage"):
        return dict(event)

    guid = event["guid"]
    source_arn = event.get("mediaPackageSourceArn") or event.get("hlsPlaylist", "")
    source_role_arn = os.environ["MEDIAPACKAGE_SOURCE_ROLE_ARN"]

    if not source_arn:
        raise ValueError("Missing source S3 URI/ARN for MediaPackage VOD asset creation.")

    if source_arn.startswith("s3://"):
        source_arn = f"arn:aws:s3:::{source_arn[5:]}"

    response = mp_vod_client.create_asset(
        Id=guid,
        PackagingGroupId=PACKAGING_GROUP_ID,
        SourceArn=source_arn,
        SourceRoleArn=source_role_arn,
    )

    result = dict(event)
    result["mediaPackageAssetId"] = response["Id"]
    result["egressEndpoints"] = response.get("EgressEndpoints", [])
    return result
