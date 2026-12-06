"""Gunicorn settings for the hosted services.

Purpose: write one access log line per request to stdout and allow slow requests to finish.
Inputs: none. Gunicorn loads this file from the working directory and reads PORT itself.
Output: lines such as "GET /productions/ 200 41ms" on stdout. The query string is left out.
Run: gunicorn config.wsgi
"""
accesslog = "-"
access_log_format = "%(m)s %(U)s %(s)s %(M)sms"
timeout = 120
