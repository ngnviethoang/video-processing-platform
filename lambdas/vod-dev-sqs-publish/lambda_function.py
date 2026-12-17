"""Publish final workflow output payload to Amazon SQS."""

import json
import os

import boto3

sqs_client = boto3.client("sqs")
SQS_QUEUE_URL = os.environ["SQS_QUEUE_URL"]


def lambda_handler(event: dict, context: object) -> dict:
    """Send completed VOD job payload as JSON message to the output SQS queue."""
    response = sqs_client.send_message(
        QueueUrl=SQS_QUEUE_URL,
        MessageBody=json.dumps(event, default=str),
    )

    result = dict(event)
    result["sqsMessageId"] = response["MessageId"]
    return result
