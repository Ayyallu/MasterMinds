# Observability (US-56)

## Request IDs and logs
- Every API response has an `X-Request-ID` header. A well-formed incoming id
  (8 to 64 of `A-Z a-z 0-9 . _ -`, e.g. from a load balancer) is kept; anything
  else is replaced. Errors return `{"detail": "Internal server error", "request_id": ...}`.
- One access line per request: method, route template
  (`/institutions/{institution_id}/exams`), status, duration, college id and
  request id. Query strings, headers and bodies are never logged, so search
  text, tokens, passwords and answers stay out. Every other log line written
  during the request carries the same id.
- `LOG_FORMAT=json` for one JSON object per line (recommended on Render);
  `LOG_LEVEL` sets the level. Uvicorn's own access log is turned off in the
  Dockerfile (`--no-access-log`) because it includes query strings; add the
  same flag if the start command is set elsewhere.

To trace a report from a user or the load test: take the `X-Request-ID` from the
response (browser dev tools, Locust failure, error tracker tag) and search the
logs for it.

## Error tracking
- Default `ERROR_TRACKER=log`: unhandled errors are logged with the stack trace.
- `ERROR_TRACKER=sentry` + `SENTRY_DSN`: each unhandled error is also sent to
  Sentry (`sentry-sdk` 3.0.2) tagged with `request_id`, `route`, `method` and
  `institution_id`. Automatic integrations are off; request data, user, cookies,
  breadcrumbs, local variables, source lines and exception messages are removed
  before sending (messages can quote stored values such as an email).
  `RELEASE_VERSION` (e.g. the git commit) groups errors by release.

## Metrics
- `GET /internal/metrics` returns Prometheus text for the worker that answers:
  `mm_http_requests_total{method,route,status}`,
  `mm_http_request_duration_seconds` (histogram), `mm_unhandled_errors_total`.
  Off (404) unless `METRICS_TOKEN` (32+ chars) is set; send it as
  `Authorization: Bearer <token>`. Each worker counts separately.

## Exam-time alert
- Each instance adds its per-minute request and 5xx counts to
  `api_minute_stats` every `OPS_INTERVAL_SECONDS` (30) and on shutdown
  (migration `0025_observability`, rows kept 2 days).
- While at least one exam is live, if each of the last `ALERT_WINDOW_MINUTES`
  (5) complete minutes had an error rate above `ALERT_ERROR_RATE` (1%) and
  together at least `ALERT_MIN_REQUESTS` (50) requests, the owner is alerted:
  email to `ALERT_OWNER_EMAIL` (needs a working email provider) and/or a JSON
  POST `{"text", "detail"}` to `ALERT_WEBHOOK_URL` (a Slack incoming webhook
  accepts it). At most one alert per `ALERT_COOLDOWN_MINUTES` (30). The alert
  holds counts only. Every alert is stored in `ops_alerts` with `delivered`.
- The check runs inside the API (with the exam scheduler). If no owner is
  configured the alert is still recorded and logged as not delivered.

## Setting it up on Render
Environment variables on `masterminds-api`: `LOG_FORMAT=json`,
`ERROR_TRACKER=sentry`, `SENTRY_DSN` (from a Sentry project), `RELEASE_VERSION`,
`METRICS_TOKEN` (only if something will scrape it), `ALERT_OWNER_EMAIL` and/or
`ALERT_WEBHOOK_URL`. Migrations run by themselves when `RUN_MIGRATIONS=true`; otherwise run
`alembic upgrade head` before deploying.
