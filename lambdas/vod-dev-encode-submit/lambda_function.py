"""Submit a MediaConvert transcoding job using a regional endpoint and job template."""

import copy
import os

import boto3

AWS_REGION = os.environ.get("AWS_REGION", "ap-southeast-1")
MEDIACONVERT_ENDPOINT = os.environ.get(
    "MEDIACONVERT_ENDPOINT",
    f"https://mediaconvert.{AWS_REGION}.amazonaws.com",
)
MEDIACONVERT_ROLE_ARN = os.environ["MEDIACONVERT_ROLE_ARN"]

mediaconvert_client = boto3.client(
    "mediaconvert",
    region_name=AWS_REGION,
    endpoint_url=MEDIACONVERT_ENDPOINT,
)


def _build_frame_capture_group(dest_bucket: str, guid: str) -> dict:
    """Build an optional MediaConvert FileGroup output for JPEG thumbnails."""
    return {
        "Name": "Frame Capture",
        "OutputGroupSettings": {
            "Type": "FILE_GROUP_SETTINGS",
            "FileGroupSettings": {
                "Destination": f"s3://{dest_bucket}/{guid}/thumbnails/",
            },
        },
        "Outputs": [
            {
                "NameModifier": "_thumb",
                "ContainerSettings": {"Container": "RAW"},
                "VideoDescription": {
                    "ScalingBehavior": "DEFAULT",
                    "CodecSettings": {
                        "Codec": "FRAME_CAPTURE",
                        "FrameCaptureSettings": {
                            "FramerateNumerator": 1,
                            "FramerateDenominator": 5,
                            "MaxCaptures": 10,
                            "Quality": 80,
                        },
                    },
                },
            }
        ],
    }


def lambda_handler(event: dict, context: object) -> dict:
    """Load template settings, apply per-job input/output overrides, and create job."""
    guid = event["guid"]
    src_bucket = event["srcBucket"]
    src_video = event["srcVideo"]
    dest_bucket = event["destBucket"]
    job_template = event["jobTemplate"]
    has_audio = bool(event.get("hasAudio", True))
    frame_capture = bool(event.get("frameCapture", False))
    is_portrait = bool(event.get("isPortrait", False))
    portrait_fit = os.environ.get("PORTRAIT_SCALING_FIT", "false").lower() == "true"

    template = mediaconvert_client.get_job_template(Name=job_template)
    settings = copy.deepcopy(template["JobTemplate"]["Settings"])

    inputs = settings.setdefault("Inputs", [{}])
    inputs[0]["FileInput"] = f"s3://{src_bucket}/{src_video}"
    inputs[0]["TimecodeSource"] = "ZEROBASED"
    if event.get("inputRotate"):
        inputs[0].setdefault("VideoSelector", {})["Rotate"] = event["inputRotate"]

    if not has_audio:
        inputs[0].pop("AudioSelectors", None)

    for group in settings.get("OutputGroups", []):
        group_settings = group.get("OutputGroupSettings", {})
        if group_settings.get("Type") == "HLS_GROUP_SETTINGS":
            group_settings["HlsGroupSettings"]["Destination"] = (
                f"s3://{dest_bucket}/{guid}/hls/"
            )
        for output in group.get("Outputs", []):
            if not has_audio:
                output.pop("AudioDescriptions", None)
            if is_portrait and portrait_fit and "VideoDescription" in output:
                output["VideoDescription"]["ScalingBehavior"] = "FIT_NO_UPSCALE"

    if frame_capture:
        settings.setdefault("OutputGroups", []).append(
            _build_frame_capture_group(dest_bucket, guid)
        )

    settings["TimecodeConfig"] = {"Source": "ZEROBASED"}

    response = mediaconvert_client.create_job(
        Role=MEDIACONVERT_ROLE_ARN,
        Settings=settings,
        AccelerationSettings={"Mode": event.get("acceleratedTranscoding", "DISABLED")},
        ClientRequestToken=guid,
        UserMetadata={
            "guid": guid,
            "workflow": event.get("workflowName", "vod-dev"),
            "jobTemplate": job_template,
        },
    )

    result = dict(event)
    result["encodeJobId"] = response["Job"]["Id"]
    result["workflowStatus"] = "Processing"
    return result
