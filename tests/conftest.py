"""No test touches the internet. What the other servers would say is recorded in fixtures/."""

import json
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
import urllib3
from django.core.cache import cache
from django.core.management import call_command

from planner import internet as outside

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, django_db_blocker):
    """The real data, loaded once with the real command."""
    with django_db_blocker.unblock():
        call_command("load_data", stdout=StringIO())


@pytest.fixture(autouse=True)
def _forget_everything():
    cache.clear()


class FakeInternet:
    """Answers for each server in the order they were given. The last one is repeated."""

    def __init__(self):
        self.answers, self.asked = {}, []

    def will_say(self, server, *answers):
        self.answers[server] = list(answers)

    def has_roads(self, *names):
        """OSRM's recorded answers, one for each call."""
        files = [FIXTURES / f"{name}_osrm.json" for name in names]
        self.will_say("router.project-osrm.org", *(json.loads(file.read_text()) for file in files))

    def request(self, method, url, fields=None):
        server = url.split("/")[2]
        assert server in self.answers, f"a test asked {server} for something"
        self.asked.append((server, fields))
        answers = self.answers[server]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if answer is None:
            raise urllib3.exceptions.ReadTimeoutError(None, url, "too slow")
        status = answer.pop("status", 200) if isinstance(answer, dict) else 200
        return SimpleNamespace(status=status, json=lambda: answer)


@pytest.fixture(autouse=True)
def internet(monkeypatch):
    """Used by every test, so that one which forgets about it fails instead of going online."""
    fake = FakeInternet()
    monkeypatch.setattr(outside.http, "request", fake.request)
    return fake
