from pathlib import Path

import pytest
from pydantic import ValidationError

from darkscout.config import Config, load_config


def test_repo_config_is_valid():
    config = load_config(Path(__file__).parent.parent / "config.yaml")
    assert config.limits.final_items <= 10


def test_typo_is_rejected():
    with pytest.raises(ValidationError):
        Config.model_validate({"topics": {"priority": {}}, "limit": {}})
