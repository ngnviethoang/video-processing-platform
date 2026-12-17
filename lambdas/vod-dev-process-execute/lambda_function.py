"""Start the processing Step Functions state machine from the ingest workflow."""

import json
import os

import boto3

sfn_client = boto3.client("stepfunctions")
PROCESSING_STATE_MACHINE_ARN = os.environ["PROCESSING_STATE_MACHINE_ARN"]


def lambda_handler(event: dict, context: object) -> dict:
    """Launch processing execution carrying forward the shared guid and metadata."""
    guid = event["guid"]
    payload = dict(event)
    payload["workflowStatus"] = "Processing"

    response = sfn_client.start_execution(
        stateMachineArn=PROCESSING_STATE_MACHINE_ARN,
        name=f"{guid}-processing",
        input=json.dumps(payload, default=str),
    )

    payload["processingExecutionArn"] = response["executionArn"]
    return payload
