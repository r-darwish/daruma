import pytest
from click.testing import CliRunner
from daruma.cli import cli
import daruma.cli

def test_cli_list_empty(temp_db, monkeypatch):
    """Verifies that an empty database triggers the proper no matching lessons message."""
    monkeypatch.setattr(daruma.cli, "db", temp_db)
    
    runner = CliRunner()
    result = runner.invoke(cli, ["list", "--all"])
    assert result.exit_code == 0
    assert "No matching lessons found." in result.output

def test_cli_list_with_lessons(temp_db, monkeypatch):
    """Verifies that lessons are output in a formatted table with metadata columns."""
    monkeypatch.setattr(daruma.cli, "db", temp_db)
    
    # Store some mock lessons
    temp_db.store_lesson("global", "global", "Global Lesson Title", "Lesson body", tech="python", tags="mcp,cli")
    temp_db.store_lesson("my-repo", "my-comp", "Repo Lesson Title", "Repo body")
    
    runner = CliRunner()
    result = runner.invoke(cli, ["list", "--all"])
    assert result.exit_code == 0
    
    # Check that our column headers exist in the Rich Table output
    assert "ID" in result.output
    assert "Scope" in result.output
    assert "Title" in result.output
    assert "Tech" in result.output
    assert "Tags" in result.output
    
    # Check that lesson values are printed correctly
    assert "Global Lesson Title" in result.output
    assert "Repo Lesson Title" in result.output
    assert "python" in result.output
    assert "mcp,cli" in result.output

def test_cli_view_lesson(temp_db, monkeypatch):
    """Verifies that viewing a lesson formats the Markdown body correctly."""
    monkeypatch.setattr(daruma.cli, "db", temp_db)
    
    lesson_id = temp_db.store_lesson(
        "global", 
        "global", 
        "My Markdown Lesson", 
        "This is the **markdown** body content."
    )
    
    runner = CliRunner()
    result = runner.invoke(cli, ["view", str(lesson_id)])
    assert result.exit_code == 0
    
    # Assert that the rendering contains the title and some words from body
    assert "My Markdown Lesson" in result.output
    assert "markdown" in result.output
