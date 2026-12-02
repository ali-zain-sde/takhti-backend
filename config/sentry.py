import sentry_sdk


def configure_sentry(
    *, dsn: str, environment: str, release: str, traces_sample_rate: float
) -> bool:
    if not dsn:
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=release or None,
        traces_sample_rate=traces_sample_rate,
        max_request_body_size="never",
        data_collection={
            "user_info": False,
            "http_bodies": [],
            "database_query_data": False,
            "stack_frame_variables": False,
        },
    )
    return True
