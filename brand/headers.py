"""WhiteNoise header hook: let other StageCraft front ends load fonts and icons from /static/brand/."""


def add_cors_headers(headers, path, url):
    if url.startswith('/static/brand/'):
        headers['Access-Control-Allow-Origin'] = '*'
