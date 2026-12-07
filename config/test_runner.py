"""Test runner that refuses network connections to other machines.

Purpose: a test that forgets to mock an outside service fails instead of calling it.
Inputs: none. Side effects: replaces socket.socket.connect while the tests run.
Connections to this machine (the CI database) and Unix sockets are allowed.
Run: python manage.py test   (selected by TEST_RUNNER in config/settings.py)
"""
import ipaddress
import socket
from unittest import mock

from django.test.runner import DiscoverRunner

real_connect = socket.socket.connect


class NetworkBlocked(AssertionError):
    pass


def is_local(address):
    host = address[0] if isinstance(address, tuple) else ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def guarded_connect(sock, address):
    if sock.family in (socket.AF_INET, socket.AF_INET6) and not is_local(address):
        raise NetworkBlocked(f"A test tried to connect to {address!r}. Mock the outside service instead.")
    return real_connect(sock, address)


class NoNetworkRunner(DiscoverRunner):
    def run_tests(self, *args, **kwargs):
        with mock.patch.object(socket.socket, "connect", guarded_connect):
            return super().run_tests(*args, **kwargs)
