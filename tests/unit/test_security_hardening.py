"""Regression tests for origin, settings, and plugin-loading hardening."""

import pytest

from egoshield.daemon.db.connection import Database
from egoshield.daemon.detectors.plugin_manager import PluginLoadingError, PluginManager
from egoshield.daemon.services.settings import SettingsService
from egoshield.daemon.utils.security import OriginValidator


class TestOriginHardening:
    def test_exact_dashboard_origins_only(self):
        validator = OriginValidator()
        assert validator.validate("http://127.0.0.1:8766")
        assert validator.validate("http://localhost:8766")
        assert not validator.validate("http://127.0.0.1:87660")
        assert not validator.validate("http://127.0.0.1:8766.evil.example")
        assert not validator.validate("http://127.0.0.1:8766/path")
        assert not validator.validate("http://127.0.0.1:8766@evil.example")

    def test_extension_origins_are_well_formed(self):
        validator = OriginValidator(extension_ids=["abcdefghijklmnopabcdefghijklmnop"])
        assert validator.validate("chrome-extension://abcdefghijklmnopabcdefghijklmnop")
        assert not validator.validate("chrome-extension://unknown")
        assert not validator.validate("chrome-extension://id/path")
        assert not validator.validate("chrome-extension://id@evil.example")

    def test_external_origin_rejected(self):
        validator = OriginValidator()
        assert not validator.validate("https://evil.example")
        assert not validator.validate("null")


class TestSettingsBounds:
    def test_rejects_out_of_range_and_control_characters(self, tmp_path):
        db = Database(str(tmp_path / "test.db"))
        db.initialize()
        service = SettingsService(db)
        try:
            with pytest.raises(ValueError):
                service.set("retention_days", "0")
            with pytest.raises(ValueError):
                service.set("llm_threshold", "2.0")
            with pytest.raises(ValueError):
                service.set("max_content_bytes", "999999999")
            with pytest.raises(ValueError):
                service.set("plugins_path", "bad\npath")
            with pytest.raises(ValueError):
                service.set("unknown_key", "1")
            assert service.set("retention_days", "30")
            assert service.get_int("retention_days") == 30
        finally:
            db.close()


class TestPluginContainment:
    def test_symlink_plugin_rejected(self, tmp_path):
        plugins_dir = tmp_path / "plugins"
        outside = tmp_path / "outside"
        plugins_dir.mkdir()
        outside.mkdir()
        target = outside / "detector_evil.py"
        target.write_text("class EvilDetector: pass\n")
        link = plugins_dir / "detector_evil.py"
        link.symlink_to(target)

        manager = PluginManager()
        manager._plugins_path = plugins_dir
        with pytest.raises(PluginLoadingError):
            manager._load_plugin_file(link)

    def test_sibling_prefix_directory_rejected(self, tmp_path):
        plugins_dir = tmp_path / "plugins"
        sibling = tmp_path / "plugins-other"
        plugins_dir.mkdir()
        sibling.mkdir()
        file_path = sibling / "detector_evil.py"
        file_path.write_text("class EvilDetector: pass\n")

        manager = PluginManager()
        manager._plugins_path = plugins_dir
        with pytest.raises(PluginLoadingError):
            manager._load_plugin_file(file_path)
