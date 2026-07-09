import os
import re
import subprocess
from typing import Tuple, Optional

# File markers used to determine the tech stack and component boundary
COMPONENT_MARKERS = {
    "go.mod": "go",
    "cargo.toml": "rust",
    "pyproject.toml": "python",
    "requirements.txt": "python",
    "package.json": "typescript",
    "dockerfile": "docker",
    "Dockerfile": "docker",
    "pom.xml": "java"
}

def is_jj_repo(directory: str) -> bool:
    """Walks up from the directory to check if a .jj directory exists."""
    current = os.path.abspath(os.path.expanduser(directory))
    while True:
        if os.path.exists(os.path.join(current, ".jj")):
            return True
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return False

def find_jj_root(directory: str) -> Optional[str]:
    """Walks up from the directory to find the path containing .jj."""
    current = os.path.abspath(os.path.expanduser(directory))
    while True:
        if os.path.exists(os.path.join(current, ".jj")):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return None

def get_jj_remote(directory: str) -> Optional[str]:
    """Retrieves remote origin URL from Jujutsu CLI."""
    try:
        res = subprocess.run(
            ["jj", "git", "remote", "list"],
            cwd=directory, capture_output=True, text=True, check=True, timeout=3
        )
        for line in res.stdout.strip().split("\n"):
            line = line.strip()
            if line.startswith("origin"):
                # Strip "origin" prefix and any colons/spaces
                remainder = line[len("origin"):].strip()
                if remainder.startswith(":"):
                    remainder = remainder[1:].strip()
                # Strip standard fetch/push suffixes if present
                url_part = remainder.split(" (")[0]
                return url_part
        return None
    except Exception:
        return None

def find_git_root(directory: str) -> Optional[str]:
    """Retrieves standard Git repository root, falling back to manual traversal if CLI fails."""
    try:
        res = subprocess.run(
            ["git", "-C", directory, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, check=True, timeout=3
        )
        return res.stdout.strip()
    except Exception:
        # Fallback: manually traverse upwards searching for .git
        current = os.path.abspath(os.path.expanduser(directory))
        while True:
            if os.path.exists(os.path.join(current, ".git")):
                return current
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent
        return None

def get_git_remote(directory: str) -> Optional[str]:
    """Retrieves standard Git remote origin URL."""
    try:
        res = subprocess.run(
            ["git", "-C", directory, "config", "--get", "remote.origin.url"],
            capture_output=True, text=True, check=True, timeout=3
        )
        return res.stdout.strip()
    except Exception:
        return None

def parse_git_remote(url: str) -> Optional[str]:
    """
    Extracts 'org/repo' from a wide range of Git remote formats:
      - git@github.com:org/repo.git
      - https://github.com/org/repo.git
      - https://github.com/org/repo
      - ssh://git@github.com:org/repo.git
    """
    if not url:
        return None
    url = url.strip()
    # Matches the domain up to the user name/org and project name, excluding any .git suffix
    pattern = r'(?:git@|https?://|ssh://git@)[^/:]+[:/]([^/]+/[^/.]+?)(?:\.git)?$'
    match = re.search(pattern, url)
    if match:
        return match.group(1)
    return None

def resolve_context(directory: str) -> Tuple[str, str, Optional[str]]:
    """
    Resolves the directory into a (repo, component, tech) tuple.
    
    - repo: 'org/repo' or 'local' if unresolved
    - component: Name of the nearest subdirectory containing a marker file relative to repo root,
                 or 'root' if no marker found
    - tech: Auto-detected technology name or None
    """
    abs_dir = os.path.abspath(os.path.expanduser(directory))
    
    # 1. Resolve repository root boundary
    if is_jj_repo(abs_dir):
        repo_root = find_jj_root(abs_dir)
    else:
        repo_root = find_git_root(abs_dir)
        
    if not repo_root:
        repo_root = abs_dir

    # 2. Resolve repository name
    raw_remote = None
    if is_jj_repo(abs_dir):
        raw_remote = get_jj_remote(abs_dir)
    else:
        raw_remote = get_git_remote(abs_dir)
        
    repo = parse_git_remote(raw_remote) if raw_remote else None
    if not repo:
        # Fallback to the folder name of the repository root directory
        repo = os.path.basename(repo_root)
        if not repo:
            repo = "local"

    tech = None
    component = "root"
    
    # Walk upwards from current dir to repo root, looking for project boundary files
    current = abs_dir
    while len(current) >= len(repo_root):
        try:
            files = os.listdir(current)
            # Inspect directory for file markers
            for marker, tech_name in COMPONENT_MARKERS.items():
                if marker in files:
                    if not tech:
                        tech = tech_name
                    if component == "root":
                        rel = os.path.relpath(current, repo_root)
                        component = "root" if rel == "." else rel
        except OSError:
            break
        
        parent = os.path.dirname(current)
        if parent == current or len(current) == len(repo_root):
            break
        current = parent

    return repo, component, tech
