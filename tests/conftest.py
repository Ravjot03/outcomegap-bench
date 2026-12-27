import pytest

from outcomegap.cases.generator import build_cases


@pytest.fixture(scope="session")
def cases():
    return build_cases()
