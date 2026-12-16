import io
import logging

from capri import log
from capri.version import get_version


def test_setup_adds_the_component_and_source():
    out = io.StringIO()
    try:
        log.setup(out, "worker", debug=False)
        logging.getLogger("capri.test").error("Run failed", extra={"run": "r1"})
        logging.getLogger("capri.test").debug("hidden")
    finally:
        logging.basicConfig(force=True)
    [line] = out.getvalue().splitlines()
    for part in [
        "level=ERROR",
        "source=tests/test_log.py:",
        'msg="Run failed"',
        "component=worker",
        "run=r1",
    ]:
        assert part in line


def test_version_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("CAPRI_VERSION", " 1.2.3 ")
    assert get_version() == "1.2.3"
