"""Record workflow failures in DynamoDB and notify the error SNS topic."""

from datetime import datetime, timezone
import json
import os

import boto3

dynamodb_resource = boto3.resource("dynamodb")
sns_client = boto3.client("sns")

table = dynamodb_resource.Table(os.environ["DYNAMODB_TABLE_NAME"])
ERROR_SNS_TOPIC_ARN = os.environ["ERROR_SNS_TOPIC_ARN"]


def _extract_error_details(event: dict) -> tuple[str | None, str]:
    """Normalize guid and error message from Step Functions Catch or EventBridge."""
    detail = event.get("detail")
    if isinstance(detail, dict):
        guid = detail.get("userMetadata", {}).get("guid")
        msg = detail.get("errorMessage") or json.dumps(detail, default=str)
        return guid, str(msg)

    guid = event.get("guid")
    error_obj = event.get("error") or event.get("Error") or ""
    cause = event.get("cause") or event.get("Cause") or event.get("errorMessage") or ""
    combined = f"{error_obj}: {cause}".strip(": ") or "Unknown pipeline error"
    return guid, combined


def lambda_handler(event: dict, context: object) -> dict:
    """Persist ERROR state to DynamoDB (if guid known) and publish alert to SNS."""
    guid, error_message = _extract_error_details(event)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if guid:
        table.update_item(
            Key={"guid": guid},
            UpdateExpression="SET #s = :s, #e = :e, #t = :t",
            ExpressionAttributeNames={
                "#s": "workflowStatus",
                "#e": "errorMessage",
                "#t": "endTime",
            },
            ExpressionAttributeValues={
                ":s": "ERROR",
                ":e": error_message[:2000],
                ":t": now_iso,
            },
        )

    alert_payload = {
        "guid": guid or "unknown",
        "workflowStatus": "ERROR",
        "errorMessage": error_message,
        "timestamp": now_iso,
    }
    sns_client.publish(
        TopicArn=ERROR_SNS_TOPIC_ARN,
        Subject=f"[VOD ERROR] {(guid or 'unknown')[:12]}",
        Message=json.dumps(alert_payload, indent=2),
    )

    return alert_payload
