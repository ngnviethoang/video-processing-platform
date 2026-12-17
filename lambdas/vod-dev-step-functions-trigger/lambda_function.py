"""Trigger the ingest Step Functions state machine on S3 ObjectCreated events."""

from datetime import datetime, timezone
import json
import os
from urllib.parse import unquote_plus
import uuid

import boto3

sfn_client = boto3.client("stepfunctions")
INGEST_STATE_MACHINE_ARN = os.environ["INGEST_STATE_MACHINE_ARN"]


def lambda_handler(event: dict, context: object) -> dict:
    """Start an ingest execution for each non-empty uploaded S3 object."""
    started_executions = []

    for record in event.get("Records", []):
        s3_info = record.get("s3", {})
        bucket = s3_info.get("bucket", {}).get("name", "")
        raw_key = s3_info.get("object", {}).get("key", "")
        key = unquote_plus(raw_key)

        if not bucket or not key or key.endswith("/"):
            continue

        guid = str(uuid.uuid4())
        payload = {
            "guid": guid,
            "srcBucket": bucket,
            "srcVideo": key,
            "startTime": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "workflowStatus": "Ingest",
        }

        response = sfn_client.start_execution(
            stateMachineArn=INGEST_STATE_MACHINE_ARN,
            name=f"{guid}-ingest",
            input=json.dumps(payload),
        )
        started_executions.append(
            {
                "guid": guid,
                "executionArn": response["executionArn"],
            }
        )

    return {"startedExecutions": started_executions}
