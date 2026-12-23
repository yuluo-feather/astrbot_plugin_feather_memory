"""结构红线：core/app 不碰 astrbot、版本载体一致、插件入口可导入。"""
from __future__ import annotations

import ast
import importlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = "data.plugins.astrbot_plugin_feather_memory"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text("utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_core_and_app_do_not_import_astrbot() -> None:
    for folder in ("core", "app"):
        for path in (ROOT / folder).rglob("*.py"):
            names = _imports(path)
            offending = [name for name in names
                         if name == "astrbot" or name.startswith("astrbot.")]
            assert not offending, f"{path} imports {offending}"


def test_core_does_not_import_outer_layers() -> None:
    for path in (ROOT / "core").rglob("*.py"):
        names = _imports(path)
        offending = [name for name in names
                     if name.startswith("adapters") or name.startswith("app")]
        assert not offending, f"{path} imports {offending}"


def test_runtime_code_does_not_import_stdlib_logging() -> None:
    """运行时代码只许经宿主 logger 记录，不许 import 标准库 logging。"""
    skip_dirs = {"tests", "webui", "views", "contract",
                 "__pycache__", ".git", ".pytest_cache",
                 ".mypy_cache", ".ruff_cache"}
    hits: list[str] = []
    for path in ROOT.rglob("*.py"):
        if any(part in skip_dirs for part in path.relative_to(ROOT).parts):
            continue
        names = _imports(path)
        for name in sorted(names):
            if name == "logging" or name.startswith("logging."):
                hits.append(f"{path.relative_to(ROOT)}: {name}")
    assert not hits, "运行时代码不得使用标准库 logging：" + "；".join(hits)


def test_version_carriers_agree() -> None:
    from data.plugins.astrbot_plugin_feather_memory.core.version import VERSION
    metadata = (ROOT / "metadata.yaml").read_text("utf-8")
    assert re.search(rf'^version:\s*"?{re.escape(VERSION)}"?$', metadata, re.M)
    assert (ROOT / "changelogs" / f"v{VERSION}.md").exists()
    main_source = (ROOT / "main.py").read_text("utf-8")
    assert "@register(PLUGIN_NAME, \"羽落\", PLUGIN_DESC, VERSION)" in main_source


def test_plugin_class_and_command_live_in_main() -> None:
    """AstrBot 按 main 模块路径绑定 handler；类放子模块会导致未绑定。"""
    module = importlib.import_module(f"{PKG}.main")
    plugin_cls = module.FeatherMemoryPlugin
    assert plugin_cls.__module__ == f"{PKG}.main"
    handler = plugin_cls.feather_memory
    assert handler.__module__ == f"{PKG}.main"
    assert not hasattr(
        importlib.import_module(f"{PKG}.adapters.host"), "FeatherMemoryPlugin")
    main_source = (ROOT / "main.py").read_text("utf-8")
    assert "@filter.command" in main_source


def test_conf_schema_defaults_enabled() -> None:
    schema = json.loads((ROOT / "_conf_schema.json").read_text("utf-8"))
    items = schema["memory"]["items"]
    assert items["enabled"]["default"] is True
    assert items["group_enabled"]["default"] is True
    assert items["daily_tag_enabled"]["default"] is True
    assert schema["api_admin_usernames"]["default"] == []
    assert schema["api_admin_view_member_memories"]["default"] is False
    assert schema["webui_enabled"]["default"] is True


def test_entry_module_exposes_plugin() -> None:
    module = importlib.import_module(f"{PKG}.main")
    assert hasattr(module, "FeatherMemoryPlugin")
    assert module.VERSION == "0.2.3"


def test_metadata_dependency_and_view() -> None:
    metadata = (ROOT / "metadata.yaml").read_text("utf-8")
    versions = re.findall(r'^version:\s*["\']?([\w.\-]+)["\']?\s*$', metadata, re.M)
    assert versions == ["0.2.3"]
    assert "category: utility" in metadata
    assert "astrbot_version: \">=4.30.4,<5\"" in metadata
    assert "羽落/astrbot_plugin_star_feather: \">=0.12.0,<1\"" in metadata
    assert "name: feather-memory" in metadata
    assert "target: plugin_page" in metadata
    assert (ROOT / "contract" / "feather-memory" / "__init__.pyi").is_file()
    assert (ROOT / "views" / "feather-memory" / "index.html").is_file()


def test_service_contract_follows_astrbot_layout() -> None:
    protocol_path = ROOT / "service_protocol.py"
    assert protocol_path.is_file()
    protocol_source = protocol_path.read_text("utf-8")
    assert '@service_contract("feather-memory")' in protocol_source
    assert "class FeatherMemoryService(Protocol)" in protocol_source
    stub = (ROOT / "contract" / "feather-memory" / "__init__.pyi").read_text("utf-8")
    assert '"""' in stub and "submit_reading" in stub
    adapter = (ROOT / "adapters" / "memory_service.py").read_text("utf-8")
    assert "from ..service_protocol import FeatherMemoryService" in adapter
    for folder in ("core", "app"):
        for candidate in (ROOT / folder).rglob("*.py"):
            assert not any(
                name == "astrbot" or name.startswith("astrbot.")
                for name in _imports(candidate))
        for candidate in (ROOT / folder).rglob("*.py"):
            names = _imports(candidate)
            assert not any("service_protocol" in name for name in names)


def test_identity_is_read_from_host_event() -> None:
    host_source = (ROOT / "adapters" / "host.py").read_text("utf-8")
    main_source = (ROOT / "main.py").read_text("utf-8")
    assert "get_platform_id()" in host_source
    assert "get_sender_id()" in host_source
    assert "is_private_chat()" in host_source
    assert "build_user_key(" in main_source


def test_main_has_no_direct_astrbot_import() -> None:
    """宿主符号经 adapters/host.py 转出，main 只定义插件类。"""
    names = _imports(ROOT / "main.py")
    assert not [name for name in names
                if name == "astrbot" or name.startswith("astrbot.")]
