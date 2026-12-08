import pytest

from loom_code.core.git.github import ForeignURLError, GitHubHelper, check_api_url


def unused_config():
    raise AssertionError("The token must not be requested for a foreign URL")


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/repos/o/r",
        "http://api.github.com/repos/o/r",
        "https://api.github.com.evil.example/repos/o/r",
        "https://user@api.github.com/repos/o/r",
        "https://api.github.com:8443/repos/o/r",
        "//evil.example/repos/o/r",
        "/repos/o/r",
    ],
)
def test_the_token_is_never_sent_outside_the_api(url):
    helper = GitHubHelper(unused_config, "Agent", "agent@example.com")
    with pytest.raises(ForeignURLError):
        helper.request("GET", url, None)


def test_api_urls_are_allowed():
    url = "https://api.github.com/repos/o/r/pulls?state=open"
    assert check_api_url(url) == url
