from mcp.server.fastmcp import FastMCP
from daruma.resolver import resolve_context, is_jj_repo
from daruma.db import DarumaDB
import subprocess
import os

mcp = FastMCP("Daruma")
db = DarumaDB()

@mcp.tool()
def get_current_context(directory: str) -> dict:
    """
    Resolves the repository name, monorepo component, and active technology stack for a given directory path.
    Use this to determine the exact coordinates of your current workspace.

    Parameters:
      - directory: The absolute path of the current workspace directory (REQUIRED).
    """
    repo, component, tech = resolve_context(directory)
    return {
        "repo": repo,
        "component": component,
        "tech": tech
    }

@mcp.tool()
def store_lesson(directory: str, title: str, content: str, scope: str = "component", tags: str = None) -> str:
    """
    Stores a learned lesson based on the current directory context.
    
    Parameters:
      - directory: The absolute path of the current workspace directory (REQUIRED).
      - title: Descriptive title of the lesson
      - content: Full lesson body (markdown format)
      - scope: Can be 'component' (folder-level), 'repository' (project-wide), or 'global' (cross-project rules)
      - tags: Optional comma-separated categories (e.g. "concurrency, mutex")
    """
    repo, component, tech = resolve_context(directory)
    
    if scope == "global":
        r, c = "global", "global"
        t = None
    elif scope == "repository":
        r, c = repo, "root"
        t = tech
    else:
        r, c = repo, component
        t = tech

    lesson_id = db.store_lesson(r, c, title, content, tech=t, tags=tags)
    return f"Lesson successfully stored under scope={scope} (repo={r}, component={c}, tech={t}) with ID {lesson_id}."

@mcp.tool()
def list_context_lessons(directory: str) -> list:
    """
    Retrieves titles and metadata of applicable lessons matching your current context.
    This automatically searches and aggregates Component, Repo, Tech-specific, and Global layers,
    sorted by architectural priority.

    Parameters:
      - directory: The absolute path of the current workspace directory (REQUIRED).
    """
    repo, component, tech = resolve_context(directory)
    return db.get_lessons(repo, component, tech)

@mcp.tool()
def read_lesson(lesson_id: int) -> dict:
    """
    Retrieves the full content of a specific lesson by its unique ID.
    Use this once you see a relevant title in list_context_lessons to read its full guidelines.
    """
    lesson = db.get_full_lesson(lesson_id)
    if not lesson:
        return {"error": f"Lesson with ID {lesson_id} not found."}
    return lesson

@mcp.tool()
def upvote_lesson(lesson_id: int) -> str:
    """
    Upvotes a specific lesson by its unique ID.
    Call this tool when you read a lesson and conclude that the information
    within the lesson is indeed relevant/useful to your current activity or plan.
    """
    success = db.upvote_lesson(lesson_id)
    if not success:
        return f"Error: Lesson with ID {lesson_id} not found."
    return f"Lesson with ID {lesson_id} was successfully upvoted."

@mcp.tool()
def search_lessons_by_tag(tag: str) -> list:
    """
    Searches for lessons globally matching a specific tag (e.g., 'security', 'css', 'concurrency'),
    regardless of repository or component context boundaries.
    """
    return db.get_lessons_by_tag(tag)

@mcp.tool()
def get_recent_merged_changes(directory: str, count: int = 10) -> list:
    """
    Retrieves recent committed/merged changes made by you in this project.
    Use this to pull historical code patterns, review modifications, and study successful merges.
    Works seamlessly in standard Git checkouts and Jujutsu (jj) co-located checkouts.

    Parameters:
      - directory: The absolute path of the current workspace directory (REQUIRED).
      - count: The number of recent changes to retrieve (default: 10).
    """
    abs_dir = os.path.abspath(os.path.expanduser(directory))
    
    # --- Jujutsu (jj) Log Resolver ---
    if is_jj_repo(abs_dir):
        try:
            # Query Jujutsu using its powerful templating logic
            cmd = [
                "jj", "log", "-r", "mine()",
                "-T", 'commit_id.shortest(12) ++ "|" ++ committer.timestamp().format("%Y-%m-%d") ++ "|" ++ description.first_line() ++ "\n"',
                "--limit", str(count)
            ]
            res = subprocess.run(cmd, cwd=abs_dir, capture_output=True, text=True, check=True, timeout=5)
            commits = []
            for line in res.stdout.strip().split("\n"):
                if not line:
                    continue
                parts = line.split("|", 2)
                if len(parts) >= 3:
                    commits.append({
                        "hash": parts[0],
                        "date": parts[1],
                        "subject": parts[2]
                    })
            return commits
        except Exception as e:
            return [{"error": f"Failed to retrieve Jujutsu history: {str(e)}"}]
            
    # --- Standard Git Log Resolver ---
    else:
        try:
            # 1. Resolve user email
            email_res = subprocess.run(
                ["git", "-C", abs_dir, "config", "user.email"],
                capture_output=True, text=True, check=True, timeout=3
            )
            email = email_res.stdout.strip()
            if not email:
                return [{"error": "Git user.email config is not configured in this directory."}]
                
            # 2. Get merges first
            cmd_merges = [
                "git", "-C", abs_dir, "log", 
                f"--author={email}", "--merges",
                f"-n", str(count),
                "--pretty=format:%H|%ad|%s", "--date=short"
            ]
            log_res = subprocess.run(cmd_merges, capture_output=True, text=True, timeout=5)
            
            # If no merges found (common in single developer repos or feature branches), fall back to any commit by user
            stdout = log_res.stdout.strip()
            if not stdout:
                cmd_all = [
                    "git", "-C", abs_dir, "log", 
                    f"--author={email}",
                    f"-n", str(count),
                    "--pretty=format:%H|%ad|%s", "--date=short"
                ]
                log_res_all = subprocess.run(cmd_all, capture_output=True, text=True, timeout=5)
                stdout = log_res_all.stdout.strip()
                
            commits = []
            for line in stdout.split("\n"):
                if not line:
                    continue
                parts = line.split("|", 2)
                if len(parts) >= 3:
                    commits.append({
                        "hash": parts[0],
                        "date": parts[1],
                        "subject": parts[2]
                    })
            return commits
        except Exception as e:
            return [{"error": f"Failed to retrieve Git history: {str(e)}"}]

# Native MCP Prompts
@mcp.prompt()
def reflect_on_milestone(directory: str) -> str:
    """
    Launches a reflection prompt guiding you to store lessons learned
    from recent achievements, PR feedback, or bug fixes.
    """
    return f"""You have completed a significant task inside the directory: {directory}.
Please reflect on the following:
1. Did you find a framework quirk or environment blocker?
2. Did you solve a performance issue or logical edge case?
3. Did the user correct your code or suggest a better design pattern?

If so, use the `store_lesson` tool to record this, so that future instances of you (or other agents) working in this project immediately benefit from this lesson."""

# Native MCP Resources
@mcp.resource("daruma://instructions")
def get_daruma_instructions() -> str:
    """
    Returns the operational core instructions for AI agents regarding Daruma.
    Agents should read this at start-up.
    """
    return """DARUMA SYSTEM INSTRUCTIONS:
- You are connected to Daruma, a contextual lessons-learned database.
- AT THE START OF ANY TASK, you are expected to call `list_context_lessons` passing the absolute path of your current workspace directory as the `directory` argument.
- This queries global, repository-wide, technology-specific, and folder-specific lessons.
- Review the titles returned. If any seem relevant to your current task, call `read_lesson` on its ID to review its full instructions BEFORE writing code.
- AFTER reading a lesson via `read_lesson`, evaluate if the information within the lesson is indeed relevant to your current activity, code modifications, or plan. If it is relevant, you MUST call `upvote_lesson` with its ID to upvote it.
- AT THE END OF THE TASK, or whenever you overcome a hard bug/test failure or receive user corrections, call `store_lesson` to lock in that lesson. This builds cumulative expertise across sessions."""

def main():
    mcp.run()

if __name__ == "__main__":
    main()
