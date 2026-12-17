"""Choose MediaConvert Job Template and encoding options from MediaInfo metadata."""

import os

DEFAULT_720P_TEMPLATE = os.environ.get("TEMPLATE_720P", "vod-dev-720p-hls")
DEFAULT_1080P_TEMPLATE = os.environ.get("TEMPLATE_1080P", "vod-dev-1080p-hls")
DEFAULT_2160P_TEMPLATE = os.environ.get("TEMPLATE_2160P", "vod-dev-2160p-hls")


def _select_template(width: int, height: int) -> str:
    """Pick the highest ABR template not exceeding the source resolution."""
    max_side = max(width, height)
    if max_side >= 3840 or min(width, height) >= 2160:
        return DEFAULT_2160P_TEMPLATE
    if max_side >= 1920 or min(width, height) >= 1080:
        return DEFAULT_1080P_TEMPLATE
    return DEFAULT_720P_TEMPLATE


def lambda_handler(event: dict, context: object) -> dict:
    """Determine MediaConvert template, rotation, frame capture, and orientation flags."""
    mediainfo = event.get("srcMediainfo", {})
    width = int(mediainfo.get("width", 0))
    height = int(mediainfo.get("height", 0))
    has_audio = bool(mediainfo.get("hasAudio", True))

    chosen_template = event.get("jobTemplate") or _select_template(width, height)
    is_portrait = height > width > 0

    result = dict(event)
    result.update(
        {
            "jobTemplate": chosen_template,
            "isPortrait": is_portrait,
            "hasAudio": has_audio,
            "acceleratedTranscoding": event.get("acceleratedTranscoding", "DISABLED"),
            "inputRotate": event.get("inputRotate", "AUTO"),
            "workflowStatus": "Processing",
        }
    )
    return result
