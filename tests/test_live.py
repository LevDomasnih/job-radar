import os

import pytest

from job_radar.api.client import FreehireClient
from job_radar.config import build_params, load_searches


@pytest.mark.live
@pytest.mark.skipif(os.getenv("RUN_LIVE_API") != "1", reason="set RUN_LIVE_API=1 to use the public network API")
def test_public_agent_search_smoke():
    config = load_searches("config/searches.yaml")
    search = config.searches[0]
    with FreehireClient() as client:
        page, _ = client.page(dict(build_params(search, config, search.queries[0]), limit=1, offset=0))
    assert page.meta.total >= 0
    assert not page.meta.ignored_params
    if page.data:
        assert page.data[0].description
