"""Start the publishing Step Functions state machine on MediaConvert COMPLETE events."""

import json
import os

import boto3

sfn_client = boto3.client("stepfunctions")
PUBLISHING_STATE_MACHINE_ARN = os.environ["PUBLISHING_STATE_MACHINE_ARN"]


def lambda_handler(event: dict, context: object) -> dict:
    """Extract job metadata from EventBridge event and invoke publishing workflow."""
    detail = event.get("detail", {})
    user_metadata = detail.get("userMetadata", {})
    guid = user_metadata.get("guid") or event.get("guid")
    if not guid:
        raise ValueError("Missing 'guid' in MediaConvert EventBridge detail.userMetadata.")

    payload = {
        "guid": guid,
        "encodeJobId": detail.get("jobId", ""),
        "encodeStatus": detail.get("status", "COMPLETE"),
        "outputGroupDetails": detail.get("outputGroupDetails", []),
    }

    response = sfn_client.start_execution(
        stateMachineArn=PUBLISHING_STATE_MACHINE_ARN,
        name=f"{guid}-publishing",
        input=json.dumps(payload, default=str),
    )

    return {
        "guid": guid,
        "publishingExecutionArn": response["executionArn"],
    }
