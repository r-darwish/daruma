# Guidelines for AI Coding Agents (AGENTS.md)

Welcome, agent. You are tasked with maintaining or extending **Daruma** (the contextual lesson-learned MCP). Please adhere to the following tactical guidelines to ensure code quality, system safety, and strict alignment across development cycles.

---

## CRITICAL INSTRUCTION: Dynamic Documentation Updates
> [!IMPORTANT]
> **As features, CLI flags, database schemas, or resolver logic are updated or added, you MUST immediately update both [README.md](README.md) and [AGENTS.md](AGENTS.md).** Do not leave files lagging behind the actual implementation. State clearly in your PR or walkthrough what updates were made to these documents.

---

## Technical Design Overview

Daruma resolves a developer's directory path into a multi-layered, prioritized coordinate:
1. **Component Layer** (`(repo, component)`): Folder containing descriptor files like `go.mod` or `cargo.toml` in the repository tree.
2. **Repository Layer** (`(repo, 'root')`): Root of the repository containing `.git` or `.jj`.
3. **Technology Layer** (`tech`): Detected tech stack (e.g. `go`, `rust`, `python`, `typescript`, `docker`) based on markers.
4. **Global Layer** (`'global', 'global'`): General, project-agnostic development patterns.

### Storage Rules
- Database resides at `~/.local/share/daruma/daruma.db`.
- **Database Concurrency**: The SQLite connection **must** enable WAL (Write-Ahead Logging) mode and use a normal sync flag. This ensures readers do not block writers and vice-versa, allowing safe multi-process local execution.
- **Pure Functions**: Ensure database and resolver functions are designed as pure, side-effect-free, easily mockable functions.

### Version Control Agnosticism
- Daruma supports standard **Git** and **Jujutsu (`jj`)**.
- Check if `.jj` is present in the ancestor tree. If so, invoke `jj` CLI wrappers instead of `git` for remote and log operations.

---

## Coding Guidelines

1. **Test-Driven Design**:
   - Every core resolver or database capability must have dedicated `pytest` tests.
   - Use `pytest` parameterized tests (`pytest.mark.parametrize`) to enforce exhaustive boundary and type coverage.
2. **Type Hinting**: All Python code must utilize modern type annotations (`typing.Tuple`, `typing.Optional`, `typing.List`, etc.).
3. **Dependency Management**: Use `uv add` to inject external dependencies. Keep dependencies strictly to the bare minimum (`mcp`, `click`, `pytest` is the default).
4. **CLI Development**: The CLI tool (`daruma`) must wrap `$EDITOR` safely. It should write templates to temporary Markdown files and retrieve them only after the process exits successfully.

---

## Database Architecture & Extensibility

### Schema Migrations (Incremental & Non-Destructive)
- **Do NOT delete or manually recreate the user's database (`daruma.db`) on schema changes.**
- Daruma implements a built-in migration runner inside `DarumaDB.init_db()` using SQLite's native `PRAGMA user_version`.
- To alter columns, create indexes, or add new tables:
  1. Open `src/daruma/db.py`.
  2. Locate the `migrations = {...}` dictionary in `init_db()`.
  3. Append a new integer key representing the next version (e.g. `3`).
  4. Associate it with a list of SQL statement strings to execute, such as:
     ```python
     3: [
         "ALTER TABLE lessons ADD COLUMN rating INTEGER DEFAULT 0;",
         "CREATE INDEX IF NOT EXISTS idx_lessons_tech ON lessons(tech);"
     ]
     ```
  5. The runner executes outstanding SQL statements sequentially on boot and updates the user version in place.

> [!WARNING]
> **SQLite ALTER TABLE Constraint Gotcha**: SQLite's `ALTER TABLE ADD COLUMN` statement does **NOT** support non-constant defaults (such as `CURRENT_TIMESTAMP`). To add datetime tracking fields during migrations:
> 1. Add the column without a default (e.g., `"ALTER TABLE lessons ADD COLUMN created TIMESTAMP;"`).
> 2. Backfill existing records in the same migration array (e.g., `"UPDATE lessons SET created = created_at WHERE created IS NULL;"`).
> 3. Explicitly insert the dynamic default (e.g., `CURRENT_TIMESTAMP`) inside the code's `INSERT` operations.

### Comma-Delimited Tag Matching
- Lessons can have multiple tags, stored as a comma-separated string (e.g. `"css, layout, animation"`).
- To execute a precise tag query while preventing substring collisions (e.g. ensuring a search for `c` does NOT return `css` or `scss`), use the following SQL pattern:
  ```sql
  WHERE (',' || REPLACE(tags, ' ', '') || ',') LIKE ('%,' || ? || ',%')
  ```
- This wraps both the query term and the database column with delimiters and strips whitespace, ensuring mathematically perfect exact-tag matching globally across all repositories. Maintain this pattern for all tag-based utilities.
