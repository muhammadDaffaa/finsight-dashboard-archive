from __future__ import annotations

import run_dashboard


def test_access_url_uses_bind_host() -> None:
    assert run_dashboard.get_access_url() == "http://0.0.0.0:8000/"
