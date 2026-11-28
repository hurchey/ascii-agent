import pytest

from agent.activities import fetch_page, is_public_url


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/tasks",
        "http://127.0.0.1:7233",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://[::1]/",
        "file:///etc/passwd",
    ],
)
async def test_refuses_private_and_non_http_urls(url: str) -> None:
    assert not await is_public_url(url)
    assert (await fetch_page(url)).startswith("Refused")


async def test_allows_public_addresses() -> None:
    assert await is_public_url("https://1.1.1.1/")
