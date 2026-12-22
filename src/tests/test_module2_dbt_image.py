"""Opt-in runtime qualification checks for the local dbt container candidate."""

import os
import subprocess

import pytest


DBT_IMAGE = os.environ.get("COGNIFLOW_DBT_QUALIFICATION_IMAGE")


@pytest.mark.skipif(not DBT_IMAGE, reason="set COGNIFLOW_DBT_QUALIFICATION_IMAGE to run the local image check")
def test_dbt_image_uses_supported_orjson_free_trino_client() -> None:
    script = (
        "import importlib.metadata as m; "
        "assert m.version('trino') == '0.341.0'; "
        "assert m.version('dbt-trino') == '1.10.6'; "
        "assert not any(d.metadata['Name'].lower() == 'orjson' for d in m.distributions()); "
        "import trino.client"
    )
    result = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--entrypoint", "python", DBT_IMAGE, "-c", script],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr or result.stdout
