from datetime import date

import pytest

from recall.documents import sample
from recall.store import Store

TODAY = date(2026, 3, 2)


@pytest.fixture
def photo() -> str:
    return sample("photosynthesis").text


@pytest.fixture
def constitution() -> str:
    return sample("indian-constitution").text


@pytest.fixture
def nn() -> str:
    return sample("neural-networks").text


@pytest.fixture
def store(tmp_path) -> Store:
    s = Store(tmp_path / "t.db")
    yield s
    s.close()


@pytest.fixture
def today() -> date:
    return TODAY
