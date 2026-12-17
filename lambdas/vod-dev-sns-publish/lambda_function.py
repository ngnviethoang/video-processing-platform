"""Publish workflow status notifications to Amazon SNS."""

import json
import os

import boto3

sns_client = boto3.client("sns")
INGEST_SNS_TOPIC_ARN = os.environ["INGEST_SNS_TOPIC_ARN"]
PUBLISH_SNS_TOPIC_ARN = os.environ["PUBLISH_SNS_TOPIC_ARN"]

SUMMARY_KEYS = (
    "guid",
    "workflowStatus",
    "srcBucket",
    "srcVideo",
    "srcMediainfo",
    "jobTemplate",
    "encodeJobId",
    "hlsUrl",
    "hlsPlaylist",
    "frameCapture",
    "archiveSource",
    "startTime",
    "endTime",
)


def lambda_handler(event: dict, context: object) -> dict:
    """Select the target SNS topic based on workflowStatus and publish JSON summary."""
    status = event.get("workflowStatus", "Ingest")
    if event.get("snsTopicArn"):
        topic_arn = event["snsTopicArn"]
    elif status == "Complete":
        topic_arn = PUBLISH_SNS_TOPIC_ARN
    else:
        topic_arn = INGEST_SNS_TOPIC_ARN

    guid = event.get("guid", "unknown")
    src_video = event.get("srcVideo", "unknown")
    subject = f"[VOD {status}] {src_video} ({guid[:8]})"[:100]

    message_body = {key: event[key] for key in SUMMARY_KEYS if key in event}
    sns_client.publish(
        TopicArn=topic_arn,
        Subject=subject,
        Message=json.dumps(message_body, indent=2, default=str),
    )

    return dict(event)
