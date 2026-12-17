"""Extract technical media metadata directly from S3 via MediaInfo and libcurl."""

import json
import os
import subprocess

import boto3
from botocore.config import Config

AWS_REGION = os.environ.get("AWS_REGION", "ap-southeast-1")
MEDIAINFO_BIN = os.environ.get("MEDIAINFO_BIN", "/opt/bin/mediainfo")
PRESIGN_EXPIRES_SECONDS = 900

s3_client = boto3.client(
    "s3",
    region_name=AWS_REGION,
    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
)


def _to_int(value: object, default: int = 0) -> int:
    """Safely parse numeric strings such as '1920' or '1920.0' into int."""
    if value is None:
        return default
    return int(float(str(value)))


def _to_float(value: object, default: float = 0.0) -> float:
    """Safely parse numeric strings into float."""
    if value is None:
        return default
    return float(str(value))


def _summarize_tracks(tracks: list[dict]) -> dict:
    """Extract normalized General, Video, and Audio fields from MediaInfo JSON."""
    general = next((t for t in tracks if t.get("@type") == "General"), {})
    video = next((t for t in tracks if t.get("@type") == "Video"), None)
    audio = [t for t in tracks if t.get("@type") == "Audio"]

    if video is None:
        raise ValueError("Source media does not contain a Video track.")

    width = _to_int(video.get("Width"))
    height = _to_int(video.get("Height"))
    duration = _to_float(video.get("Duration") or general.get("Duration"))
    frame_rate = _to_float(video.get("FrameRate") or general.get("FrameRate"))

    summary = {
        "container": general.get("Format", ""),
        "duration": round(duration, 3),
        "width": width,
        "height": height,
        "codec": video.get("Format", ""),
        "aspectRatio": video.get("DisplayAspectRatio_String") or video.get("DisplayAspectRatio", ""),
        "frameRate": round(frame_rate, 3),
        "rotation": _to_float(video.get("Rotation"), 0.0),
        "hasAudio": len(audio) > 0,
        "audioTracks": [
            {
                "codec": track.get("Format", ""),
                "channels": _to_int(track.get("Channels")),
                "samplingRate": _to_int(track.get("SamplingRate")),
                "language": track.get("Language", ""),
            }
            for track in audio
        ],
    }
    return summary


def lambda_handler(event: dict, context: object) -> dict:
    """Generate a temporary S3 presigned URL and inspect media tracks with MediaInfo."""
    src_bucket = event["srcBucket"]
    src_video = event["srcVideo"]

    presigned_url = s3_client.generate_presigned_url(
        "get_object",
        Params={"Bucket": src_bucket, "Key": src_video},
        ExpiresIn=PRESIGN_EXPIRES_SECONDS,
    )

    proc = subprocess.run(
        [MEDIAINFO_BIN, "--Output=JSON", presigned_url],
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"MediaInfo failed ({proc.returncode}): {proc.stderr.strip()}")

    raw_json = json.loads(proc.stdout)
    tracks = raw_json.get("media", {}).get("track", [])

    result = dict(event)
    result["srcMediainfo"] = _summarize_tracks(tracks)
    return result
