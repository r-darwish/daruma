import pytest
import os
from daruma.resolver import parse_git_remote, resolve_context

# Parameterized test for Git remote URL parsing regex
@pytest.mark.parametrize(
    "url, expected",
    [
        ("git@github.com:wiz-sec/wiz.git", "wiz-sec/wiz"),
        ("git@github.com:wiz-sec/wiz", "wiz-sec/wiz"),
        ("https://github.com/wiz-sec/wiz.git", "wiz-sec/wiz"),
        ("https://github.com/wiz-sec/wiz", "wiz-sec/wiz"),
        ("git@gitlab.com:organization/project-name.git", "organization/project-name"),
        ("ssh://git@github.com/org/subproject.git", "org/subproject"),
        ("ssh://git@github.com:org/subproject", "org/subproject"),
        ("", None),
        ("   ", None),
        ("invalid-remote-format", None),
    ]
)
def test_parse_git_remote(url, expected):
    """Asserts that various remote URL patterns resolve cleanly to 'org/repo' format."""
    assert parse_git_remote(url) == expected


def test_resolve_context_flat_and_monorepo(tmp_path):
    """
    Creates a physical mock repository layout inside a temporary testing directory
    to test up-traversal boundaries, component naming, and tech stack detection.
    """
    # Create mock repo root
    repo_root = tmp_path / "mock-project"
    repo_root.mkdir()
    
    # Mock a git repository by creating a .git file/directory
    git_dir = repo_root / ".git"
    git_dir.mkdir()
    
    # 1. Test Root Context (no markers yet)
    repo, component, tech = resolve_context(str(repo_root))
    assert repo == "mock-project"  # Resolved dynamically to the folder name
    assert component == "root"
    assert tech is None
    
    # 2. Test nested component 1 (Go component)
    auth_dir = repo_root / "services" / "auth"
    auth_dir.mkdir(parents=True)
    
    # Add go.mod marker inside auth_dir
    go_mod = auth_dir / "go.mod"
    go_mod.write_text("module auth")
    
    repo, component, tech = resolve_context(str(auth_dir))
    assert repo == "mock-project"
    assert component == "services/auth"
    assert tech == "go"
    
    # 3. Test nested component 2 (Rust component)
    gateway_dir = repo_root / "services" / "gateway"
    gateway_dir.mkdir(parents=True)
    
    # Add cargo.toml marker inside gateway_dir
    cargo_toml = gateway_dir / "cargo.toml"
    cargo_toml.write_text("[package]")
    
    repo, component, tech = resolve_context(str(gateway_dir))
    assert repo == "mock-project"
    assert component == "services/gateway"
    assert tech == "rust"
    
    # 4. Test nested child directory inside Go component (should resolve to services/auth context)
    nested_child = auth_dir / "internal" / "token"
    nested_child.mkdir(parents=True)
    
    repo, component, tech = resolve_context(str(nested_child))
    assert repo == "mock-project"
    assert component == "services/auth"  # Properly stopped at go.mod boundary ascending
    assert tech == "go"
