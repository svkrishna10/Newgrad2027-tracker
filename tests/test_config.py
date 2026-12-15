import pytest

from newgrad_engine import config, paths


def test_missing_config_uses_validated_safe_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "CONFIG_PATH", str(tmp_path / "missing.json"))
    cfg = config.load_config()
    assert cfg["regions"] == ["US"]
    assert cfg["role_scope"] == "tech"
    assert cfg["cycles"] == ["New Grad 2027", "New Grad 2026"]
    assert cfg["max_yoe"] == 1 and cfg["include_hardware"] is True


def test_malformed_existing_config_is_fatal(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text('{"regions":', encoding="utf-8")
    monkeypatch.setattr(paths, "CONFIG_PATH", str(path))
    with pytest.raises(config.ConfigError, match="unreadable"):
        config.load_config()


@pytest.mark.parametrize(
    "raw, message",
    [
        ({"regions": []}, "regions must contain"),
        ({"regions": ["Mars"]}, "unsupported regions"),
        ({"cycles": ["Summer 2027"]}, "cycles must use labels"),
        ({"max_yoe": 9}, "max_yoe"),
        ({"include_hardware": "yes"}, "true or false"),
        ({"workday_shards": 0}, "workday_shards"),
        ({"include_international": "yes"}, "true or false"),
        ({"max_age_days": True}, "must be an integer"),
    ],
)
def test_scope_configuration_rejects_unsafe_shapes(raw, message):
    with pytest.raises(config.ConfigError, match=message):
        config.validate_config(raw)


def test_empty_regions_fail_closed_even_for_unvalidated_callers():
    assert config.restrict_region({"regions": []}) is True

