"""Batch status: who writes it, and how the tray's poll reads it.

DynamoDB table "pdf_jobs" (single table):
  pk = "BATCH#<batch_id>", sk = "META"           -> total, ready, failed, created_at
  pk = "BATCH#<batch_id>", sk = "FILE#<doc_id>"  -> status, version, s3_key, sha256, fail_reason, updated_at
  status: queued -> rendering -> ready | failed
"""
import json
import os
import time

import boto3
from botocore.exceptions import ClientError

TABLE = os.environ.get("JOBS_TABLE", "pdf_jobs")
ddb = boto3.client("dynamodb")


def _now():
    return int(time.time())


def _transition(batch_id, doc_id, new_status, counter, extra_set="", extra_vals=None):
    """Flip one file's status and bump the batch counter in ONE transaction.

    The condition (file not already ready/failed) means a retried or duplicate
    message can never count the same file twice.
    Returns False if the file was already final (safe to ignore).
    """
    pk = {"S": f"BATCH#{batch_id}"}
    vals = {
        ":new": {"S": new_status},
        ":ready": {"S": "ready"},
        ":failed": {"S": "failed"},
        ":now": {"N": str(_now())},
        **(extra_vals or {}),
    }
    try:
        ddb.transact_write_items(TransactItems=[
            {"Update": {
                "TableName": TABLE,
                "Key": {"pk": pk, "sk": {"S": f"FILE#{doc_id}"}},
                "UpdateExpression": "SET #s = :new, updated_at = :now" + extra_set,
                "ConditionExpression": "#s <> :ready AND #s <> :failed",
                "ExpressionAttributeNames": {"#s": "status"},
                "ExpressionAttributeValues": vals,
            }},
            {"Update": {
                "TableName": TABLE,
                "Key": {"pk": pk, "sk": {"S": "META"}},
                "UpdateExpression": f"ADD {counter} :one",
                "ExpressionAttributeValues": {":one": {"N": "1"}},
            }},
        ])
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "TransactionCanceledException":
            return False  # already ready/failed: duplicate delivery, nothing to do
        raise


# ---------------------------------------------------------------- writers

def mark_ready(batch_id, doc_id, s3_key, sha256):
    """Called by the batch renderer AFTER the PDF is safely in S3."""
    return _transition(
        batch_id, doc_id, "ready", "ready",
        extra_set=", s3_key = :k, sha256 = :h",
        extra_vals={":k": {"S": s3_key}, ":h": {"S": sha256}},
    )


def mark_failed_handler(event, context):
    """The 'Mark failed' Lambda: triggered by the dead-letter queue."""
    for record in event["Records"]:
        msg = json.loads(record["body"])
        _transition(
            msg["batch_id"], msg["doc_id"], "failed", "failed",
            extra_set=", fail_reason = :err",
            extra_vals={":err": {"S": "Failed after 3 attempts"}},
        )
    # Returning normally deletes the DLQ messages.


# ---------------------------------------------------------------- reader

def get_batch_handler(event, context):
    """GET /batches/{id}  (the tray polls this every 2 s)

    The API Gateway authorizer has already checked the 15-min job token and
    put the batch id it was issued for in the request context.
    """
    batch_id = event["pathParameters"]["id"]
    if event["requestContext"]["authorizer"].get("batch_id") != batch_id:
        return {"statusCode": 403, "body": ""}

    # One query returns the META item and every FILE item (<= 101 items, ~30 KB).
    items, kwargs = [], {
        "TableName": TABLE,
        "KeyConditionExpression": "pk = :pk",
        "ExpressionAttributeValues": {":pk": {"S": f"BATCH#{batch_id}"}},
    }
    while True:
        page = ddb.query(**kwargs)
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    meta = next((i for i in items if i["sk"]["S"] == "META"), None)
    if meta is None:
        return {"statusCode": 404, "body": ""}

    total = int(meta["total"]["N"])
    ready = int(meta.get("ready", {"N": "0"})["N"])
    failed = int(meta.get("failed", {"N": "0"})["N"])

    files = [{
        "doc_id": i["sk"]["S"][len("FILE#"):],
        "status": i["status"]["S"],
        "version": int(i["version"]["N"]),
        "error": i.get("fail_reason", {}).get("S"),
        # No URL here: the browser asks for a 15-min signed URL only when it downloads.
    } for i in items if i["sk"]["S"].startswith("FILE#")]

    body = {
        "batch_id": batch_id,
        "total": total,
        "ready": ready,
        "failed": failed,
        "done": ready + failed == total,
        "label": f"{ready} of {total} ready",
        "files": sorted(files, key=lambda f: (f["status"] != "failed", f["doc_id"])),
    }
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body),
    }
