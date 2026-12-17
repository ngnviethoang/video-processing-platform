"""Upsert workflow job metadata in DynamoDB keyed by guid."""

from decimal import Decimal
import os

import boto3

dynamodb_resource = boto3.resource("dynamodb")
TABLE_NAME = os.environ["DYNAMODB_TABLE_NAME"]
table = dynamodb_resource.Table(TABLE_NAME)


def _to_dynamodb_safe(value: object) -> object:
    """Convert floats recursively into Decimal for DynamoDB resource API."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_dynamodb_safe(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_to_dynamodb_safe(item) for item in value]
    return value


def lambda_handler(event: dict, context: object) -> dict:
    """Update DynamoDB job record with all non-null attributes from event."""
    guid = event.get("guid")
    if not guid:
        raise ValueError("Missing required 'guid' in event.")

    attributes = {k: _to_dynamodb_safe(v) for k, v in event.items() if k != "guid" and v is not None}
    if not attributes:
        return dict(event)

    expr_names = {}
    expr_values = {}
    set_clauses = []

    for idx, (key, val) in enumerate(attributes.items()):
        name_token = f"#k{idx}"
        val_token = f":v{idx}"
        expr_names[name_token] = key
        expr_values[val_token] = val
        set_clauses.append(f"{name_token} = {val_token}")

    table.update_item(
        Key={"guid": guid},
        UpdateExpression="SET " + ", ".join(set_clauses),
        ExpressionAttributeNames=expr_names,
        ExpressionAttributeValues=expr_values,
    )

    return dict(event)
