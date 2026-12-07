"""Gunicorn settings for the hosted services.

Purpose: write one access log line per request to stdout and keep serving other requests
while one waits on the model. With threads, `timeout` restarts a worker that stops
responding; it does not cut off a slow request (the model call has its own 20 second limit).
Inputs: none. Gunicorn loads this file from the working directory and reads PORT itself.
Output: lines such as "GET /productions/ 200 41ms" on stdout. The query string is left out.
Run: gunicorn config.wsgi
"""
accesslog = "-"
access_log_format = "%(m)s %(U)s %(s)s %(M)sms"
timeout = 120
threads = 4
