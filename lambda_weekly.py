"""Invoke the same weekly forecast from an AWS Lambda JSON event."""

from serve_weekly import invoke


def handler(event, context):
    try:
        return invoke(event)
    except ValueError as error:
        return {"error": str(error)}
