"""No test touches the internet. What the other servers would say is recorded in fixtures/."""

import json
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
import urllib3
from django.core.cache import cache
from django.core.management import call_command
from hypothesis import Phase, settings

from planner import clients

FIXTURES = Path(__file__).parent / "fixtures"
OSRM, VALHALLA = "router.project-osrm.org", "valhalla1.openstreetmap.de"
PHOTON, NOMINATIM = "photon.komoot.io", "nominatim.openstreetmap.org"


# For scripts/plant_bugs.py, where a test that fails need not look for its simplest example.
settings.register_profile("quick", phases=[Phase.explicit, Phase.generate], database=None)


def recorded(name: str):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, django_db_blocker):
    """The real data, loaded once with the real command."""
    with django_db_blocker.unblock():
        call_command("load_data", stdout=StringIO())


@pytest.fixture(autouse=True)
def _forget_everything():
    cache.clear()


class FakeInternet:
    """Answers for each server in the order they were given. The last one is repeated.

    An answer can be a whole `(status, json)`, or None for a server that never answers.
    """

    def __init__(self):
        self.answers, self.asked, self.urls = {}, [], []

    def will_say(self, server, *answers):
        self.answers[server] = list(answers)

    def has_roads(self, *names):
        """OSRM's recorded answers, one for each call."""
        self.will_say(OSRM, *(recorded(f"{name}_osrm") for name in names))

    def knows_addresses(self):
        """Photon's recorded answers."""
        answers = recorded("photon")
        self.will_say(PHOTON, lambda fields: answers[fields["q"]])

    def request(self, method, url, fields=None, timeout=None):
        server = url.split("/")[2]
        assert server in self.answers, f"a test asked {server} for something"
        assert timeout.connect_timeout <= 2, "nobody waits long for a server that is down"
        assert timeout.read_timeout <= 4
        self.asked.append((server, fields))
        self.urls.append(url)
        answers = self.answers[server]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if callable(answer):
            answer = answer(fields)
        if answer is None:
            raise urllib3.exceptions.ReadTimeoutError(None, url, "too slow")
        status, data = answer if isinstance(answer, tuple) else (200, answer)
        return SimpleNamespace(status=status, json=lambda: data)


@pytest.fixture(autouse=True)
def internet(monkeypatch):
    """Used by every test, so that one which forgets about it fails instead of going online."""
    fake = FakeInternet()
    monkeypatch.setattr(clients.http, "request", fake.request)
    return fake
