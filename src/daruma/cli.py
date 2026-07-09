import click
import sys
import os
import tempfile
import subprocess
import re
import shutil
from daruma.db import DarumaDB
from daruma.resolver import resolve_context

db = DarumaDB()

def parse_markdown_with_frontmatter(content: str) -> tuple[dict[str, str], str]:
    """
    Parses a Markdown document with YAML-style frontmatter.
    Returns a dictionary of parsed keys/values and the raw body.
    """
    match = re.match(r"^---\n(.*?)\n---\n(.*)", content, re.DOTALL)
    if not match:
        return {}, content.strip()
        
    frontmatter_str, body = match.groups()
    metadata = {}
    for line in frontmatter_str.split("\n"):
        if ":" in line:
            k, v = line.split(":", 1)
            # Strip outer quotes if they exist
            val = v.strip().strip('"').strip("'")
            metadata[k.strip().lower()] = val
            
    return metadata, body.strip()

def edit_in_editor(initial_content: str = "") -> str:
    """
    Launches the user's preferred command line text editor.
    Respects $EDITOR, falling back to nvim, then nano, then vi.
    """
    editor = os.environ.get("EDITOR")
    if not editor:
        # Fallback cascade
        for candidate in ["nvim", "nano", "vi"]:
            if subprocess.run(["which", candidate], capture_output=True).returncode == 0:
                editor = candidate
                break
        if not editor:
            editor = "vi" # absolute fallback

    with tempfile.NamedTemporaryFile(suffix=".md", delete=False, mode="w+", encoding="utf-8") as tf:
        tf.write(initial_content)
        temp_path = tf.name
        
    try:
        # Run editor in foreground, passing terminal stdin/stdout
        subprocess.run([editor, temp_path], check=True)
        with open(temp_path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception as e:
        click.echo(f"Error running editor {editor}: {str(e)}", err=True)
        return ""
    finally:
        try:
            os.unlink(temp_path)
        except OSError:
            pass

@click.group()
def cli():
    """Daruma (だるま): Local Contextual Lesson-Learned Manager"""
    pass

@cli.command()
@click.option("--dir", "-d", default=".", help="Directory context to resolve.")
@click.option("--global", "is_global", is_flag=True, help="Store as a global lesson.")
@click.option("--tech", "-t", help="Override auto-detected technology layer.")
@click.option("--tags", help="Comma-separated tags.")
def add(dir, is_global, tech, tags):
    """Add a new lesson interactively via $EDITOR."""
    repo, component, resolved_tech = resolve_context(dir)
    tech = tech or resolved_tech
    
    title_default = "My New Lesson"
    tech_str = tech or "none"
    tags_str = tags or "none"
    scope_str = "Global" if is_global else f"{repo}:{component}"
    
    template = (
        f"---\n"
        f"title: \"{title_default}\"\n"
        f"scope: {scope_str}\n"
        f"repo: {repo if not is_global else 'global'}\n"
        f"component: {component if not is_global else 'global'}\n"
        f"tech: {tech_str}\n"
        f"tags: {tags_str}\n"
        f"---\n\n"
        f"# {title_default}\n\n"
        f"## Problem / Context\n"
        f"Describe the context and the problem encountered here...\n\n"
        f"## Solution / Lesson Learned\n"
        f"Write down the resolution, key rule, or troubleshooting guide..."
    )
    
    content = edit_in_editor(template)
    if not content or content == template:
        click.echo("No changes detected or empty content. Aborting.")
        return
        
    metadata, body = parse_markdown_with_frontmatter(content)
    
    # Extract metadata from frontmatter, falling back to arguments or defaults
    title = metadata.get("title", title_default).strip()
    parsed_tech = metadata.get("tech", tech_str).strip()
    parsed_tags = metadata.get("tags", tags_str).strip()
    
    # Normalize "none" strings
    final_tech = None if parsed_tech.lower() in ("none", "") else parsed_tech
    final_tags = None if parsed_tags.lower() in ("none", "") else parsed_tags
    
    r = "global" if is_global else repo
    c = "global" if is_global else component
    
    lesson_id = db.store_lesson(r, c, title, body, tech=final_tech, tags=final_tags)
    click.echo(f"🎉 Lesson successfully saved with ID: {lesson_id}")

def format_scope(l: dict) -> str:
    """Formats the scope details of a lesson to be clear and descriptive."""
    if l["repo"] == "global" and l["component"] == "global":
        if l["tech"]:
            return f"Tech ({l['tech']})"
        return "Global"
    elif l["component"] == "global":
        return f"Repo ({l['repo']})"
    else:
        return f"Comp ({l['repo']} @ {l['component']})"


@cli.command(name="list")
@click.option("--dir", "-d", default=".", help="Directory context to list.")
@click.option("--tag", "-t", default=None, help="Global tag search query.")
@click.option("--all", "-a", "show_all", is_flag=True, help="Show all lessons stored globally.")
def list_lessons(dir, tag, show_all):
    """List lessons relevant to your current directory context, filter globally by tag, or list everything."""
    if show_all:
        lessons = db.get_all_lessons()
        header = "All Lessons (Global Cache)"
    elif tag:
        lessons = db.get_lessons_by_tag(tag)
        header = f"Lessons matching tag: {tag}"
    else:
        repo, component, tech = resolve_context(dir)
        lessons = db.get_lessons(repo, component, tech)
        header = f"Relevant Lessons ({repo}:{component} | tech={tech})"

    if not lessons:
        click.echo("No matching lessons found.")
        return

    click.echo(f"\n--- {header} ---")
    for l in lessons:
        scope = format_scope(l)
        tech_tag = f" [{l['tech']}]" if l["tech"] else ""
        tags_str = f" ({l['tags']})" if l["tags"] else ""
        click.echo(f"ID {l['id']:>3} | Scope: {scope:<25} | Title: {l['title']}{tech_tag}{tags_str} (👀 {l['read']} 👍 {l['upvoted']})")
    click.echo("")


@cli.command()
@click.argument("lesson_id", type=int)
def view(lesson_id):
    """View the full text of a specific lesson, utilizing glow if available."""
    lesson = db.get_full_lesson(lesson_id)
    if not lesson:
        click.echo(f"Error: Lesson with ID {lesson_id} not found.", err=True)
        sys.exit(1)
        
    scope = format_scope(lesson)
    
    # Construct clean Markdown with standard YAML Frontmatter AND visible blockquote metadata
    markdown_out = (
        f"---\n"
        f"id: {lesson['id']}\n"
        f"title: \"{lesson['title']}\"\n"
        f"scope: {scope}\n"
        f"repo: {lesson['repo']}\n"
        f"component: {lesson['component']}\n"
        f"tech: {lesson['tech'] or 'none'}\n"
        f"tags: {lesson['tags'] or 'none'}\n"
        f"created: {lesson['created'] or lesson['created_at']}\n"
        f"read_count: {lesson['read']}\n"
        f"upvotes: {lesson['upvoted']}\n"
        f"---\n\n"
        f"# {lesson['title']}\n\n"
        f"> **Lesson Metadata**\n"
        f"> - **ID**: `{lesson['id']}`\n"
        f"> - **Scope**: `{scope}`\n"
        f"> - **Repo**: `{lesson['repo']}`\n"
        f"> - **Component**: `{lesson['component']}`\n"
        f"> - **Tech**: `{lesson['tech'] or 'none'}`\n"
        f"> - **Tags**: `{lesson['tags'] or 'none'}`\n"
        f"> - **Created**: {lesson['created'] or lesson['created_at']}\n"
        f"> - **Times Read**: `{lesson['read']}`\n"
        f"> - **AI Upvotes**: `{lesson['upvoted']}`\n\n"
        f"{lesson['content']}\n"
    )
    
    # Render with glow if installed
    glow_path = shutil.which("glow")
    if glow_path:
        try:
            subprocess.run([glow_path, "-p", "-"], input=markdown_out, text=True, check=True)
            return
        except Exception:
            pass
            
    # Fallback to standard echo
    click.echo(markdown_out)


@cli.command()
@click.argument("lesson_id", type=int)
def edit(lesson_id):
    """Edit an existing lesson interactively via $EDITOR using YAML frontmatter."""
    lesson = db.get_full_lesson(lesson_id)
    if not lesson:
        click.echo(f"Error: Lesson with ID {lesson_id} not found.", err=True)
        sys.exit(1)
        
    scope_str = "Global" if lesson["repo"] == "global" else f"{lesson['repo']}:{lesson['component']}"
    
    # Pre-populate workspace with metadata in YAML Frontmatter
    template = (
        f"---\n"
        f"title: \"{lesson['title']}\"\n"
        f"scope: {scope_str}\n"
        f"repo: {lesson['repo']}\n"
        f"component: {lesson['component']}\n"
        f"tech: {lesson['tech'] or 'none'}\n"
        f"tags: {lesson['tags'] or 'none'}\n"
        f"---\n\n"
        f"{lesson['content']}\n"
    )
    
    updated_content = edit_in_editor(template)
    if not updated_content or updated_content == template:
        click.echo("No modifications made. Aborting.")
        return
        
    metadata, body = parse_markdown_with_frontmatter(updated_content)
    
    # Extract metadata from frontmatter, falling back to database column values
    title = metadata.get("title", lesson["title"]).strip()
    parsed_tech = metadata.get("tech", lesson["tech"] or "none").strip()
    parsed_tags = metadata.get("tags", lesson["tags"] or "none").strip()
    
    final_tech = None if parsed_tech.lower() in ("none", "") else parsed_tech
    final_tags = None if parsed_tags.lower() in ("none", "") else parsed_tags
    
    success = db.update_lesson(lesson_id, title, body, tech=final_tech, tags=final_tags)
    if success:
        click.echo(f"🎉 Lesson {lesson_id} updated successfully.")
    else:
        click.echo(f"Error: Failed to update lesson {lesson_id}.", err=True)

@cli.command()
@click.argument("lesson_id", type=int)
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt.")
def delete(lesson_id, yes):
    """Delete a lesson from the database."""
    lesson = db.get_full_lesson(lesson_id)
    if not lesson:
        click.echo(f"Error: Lesson with ID {lesson_id} not found.", err=True)
        sys.exit(1)
        
    if not yes:
        click.confirm(f"Are you sure you want to delete lesson {lesson_id} ('{lesson['title']}')?", abort=True)
        
    success = db.delete_lesson(lesson_id)
    if success:
        click.echo(f"🗑️ Lesson {lesson_id} deleted successfully.")
    else:
        click.echo(f"Error: Failed to delete lesson {lesson_id}.", err=True)

@cli.command(name="rename-repo")
@click.argument("old_repo")
@click.argument("new_repo")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt.")
def rename_repo(old_repo, new_repo, yes):
    """Rename all references to OLD_REPO to NEW_REPO across the database."""
    if not yes:
        click.confirm(f"Are you sure you want to rename all records from '{old_repo}' to '{new_repo}'?", abort=True)
        
    counts = db.rename_repository(old_repo, new_repo)
    total_updates = sum(counts.values())
    
    if total_updates == 0:
        click.echo(f"No records found referencing repository '{old_repo}'. Database unchanged.")
        return
        
    click.echo(f"🎉 Successfully renamed '{old_repo}' to '{new_repo}':")
    click.echo(f"  - Lessons updated: {counts['lessons']}")
    click.echo(f"  - Component links updated: {counts['component_links']}")
    click.echo(f"  - Repo links (source) updated: {counts['repo_links_source']}")
    click.echo(f"  - Repo links (target) updated: {counts['repo_links_target']}")

if __name__ == "__main__":
    cli()
