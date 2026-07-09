import sqlite3
import os
from typing import List, Dict, Any, Tuple, Optional

DEFAULT_DB_PATH = os.path.expanduser("~/.local/share/daruma/daruma.db")

class DarumaDB:
    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = db_path
        # Ensure directory exists
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self.init_db()

    def get_connection(self) -> sqlite3.Connection:
        """Establishes connection, forcing Row factory and concurrent-safe WAL mode."""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        # Enable WAL mode so readers never block writers (and vice versa)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def init_db(self):
        """Initializes tables using a built-in schema migration runner."""
        migrations = {
            1: [
                # Initial Tables setup
                """
                CREATE TABLE IF NOT EXISTS lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    repo TEXT NOT NULL,
                    component TEXT NOT NULL,
                    tech TEXT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tags TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """,
                """
                CREATE TABLE IF NOT EXISTS component_links (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    repo TEXT NOT NULL,
                    source_component TEXT NOT NULL,
                    target_component TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """,
                """
                CREATE TABLE IF NOT EXISTS repo_links (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_repo TEXT NOT NULL,
                    target_repo TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            ],
            2: [
                "ALTER TABLE lessons ADD COLUMN created TIMESTAMP;",
                "ALTER TABLE lessons ADD COLUMN read INTEGER DEFAULT 0;",
                "ALTER TABLE lessons ADD COLUMN upvoted INTEGER DEFAULT 0;",
                "UPDATE lessons SET created = created_at WHERE created IS NULL;"
            ]
        }
        
        with self.get_connection() as conn:
            # Query existing schema version
            user_version = conn.execute("PRAGMA user_version;").fetchone()[0]
            
            # Apply outstanding migrations
            for version in sorted(migrations.keys()):
                if user_version < version:
                    for sql in migrations[version]:
                        conn.execute(sql)
                    conn.execute(f"PRAGMA user_version = {version};")
            conn.commit()

    def upvote_lesson(self, lesson_id: int) -> bool:
        """Increments the upvoted count of a lesson by 1."""
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("UPDATE lessons SET upvoted = upvoted + 1 WHERE id = ?", (lesson_id,))
            conn.commit()
            return cur.rowcount > 0

    def store_lesson(self, repo: str, component: str, title: str, content: str, tech: Optional[str] = None, tags: Optional[str] = None) -> int:
        """Stores a new lesson in the database."""
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO lessons (repo, component, tech, title, content, tags, created)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (repo, component, tech, title, content, tags)
            )
            conn.commit()
            return cur.lastrowid

    def get_lessons(self, repo: str, component: str, tech: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Retrieves matching lessons prioritized by structural closeness:
        1. Specific component in specific repo
        2. Repository-wide root lesson
        3. Technology-wide lesson (any repo)
        4. Global-wide lesson
        """
        query = """
            SELECT id, repo, component, tech, title, tags, created_at, created, read, upvoted, SUBSTR(content, 1, 100) as preview
            FROM lessons 
            WHERE (repo = 'global' AND component = 'global' AND (tech IS NULL OR tech = ?))
               OR (repo = ? AND component = 'root' AND (tech IS NULL OR tech = ?))
               OR (repo = ? AND component = ?)
            ORDER BY 
               CASE 
                 WHEN repo = ? AND component = ? THEN 1
                 WHEN repo = ? AND component = 'root' THEN 2
                 WHEN tech = ? AND tech IS NOT NULL THEN 3
                 ELSE 4
               END ASC, created_at DESC
        """
        with self.get_connection() as conn:
            # We supply arguments matching query slots (9 slots total)
            rows = conn.execute(query, (
                tech,
                repo, tech,
                repo, component,
                repo, component,
                repo, tech
            )).fetchall()
            return [dict(row) for row in rows]

    def get_full_lesson(self, lesson_id: int) -> Optional[Dict[str, Any]]:
        """Retrieves a full lesson's database columns, incrementing its read count."""
        with self.get_connection() as conn:
            # Increment read count
            conn.execute("UPDATE lessons SET read = read + 1 WHERE id = ?", (lesson_id,))
            conn.commit()
            
            row = conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
            return dict(row) if row else None

    def update_lesson(self, lesson_id: int, title: str, content: str, tech: Optional[str] = None, tags: Optional[str] = None) -> bool:
        """Updates an existing lesson in place, resetting updated_at."""
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                UPDATE lessons 
                SET title = ?, content = ?, tech = ?, tags = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (title, content, tech, tags, lesson_id)
            )
            conn.commit()
            return cur.rowcount > 0

    def delete_lesson(self, lesson_id: int) -> bool:
        """Deletes a lesson from the database."""
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM lessons WHERE id = ?", (lesson_id,))
            conn.commit()
            return cur.rowcount > 0

    def rename_repository(self, old_repo: str, new_repo: str) -> Dict[str, int]:
        """
        Renames all occurrences of old_repo to new_repo across lessons,
        component_links, and repo_links tables in a single transaction.
        """
        counts = {
            "lessons": 0,
            "component_links": 0,
            "repo_links_source": 0,
            "repo_links_target": 0
        }
        with self.get_connection() as conn:
            cur = conn.cursor()
            
            # Update lessons
            cur.execute("UPDATE lessons SET repo = ? WHERE repo = ?", (new_repo, old_repo))
            counts["lessons"] = cur.rowcount
            
            # Update component links
            cur.execute("UPDATE component_links SET repo = ? WHERE repo = ?", (new_repo, old_repo))
            counts["component_links"] = cur.rowcount
            
            # Update repo links (source)
            cur.execute("UPDATE repo_links SET source_repo = ? WHERE source_repo = ?", (new_repo, old_repo))
            counts["repo_links_source"] = cur.rowcount
            
            # Update repo links (target)
            cur.execute("UPDATE repo_links SET target_repo = ? WHERE target_repo = ?", (new_repo, old_repo))
            counts["repo_links_target"] = cur.rowcount
            
            conn.commit()
            
        return counts

    def add_component_link(self, repo: str, source: str, target: str, reason: str) -> int:
        """Links component A with component B under a specific reason."""
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO component_links (repo, source_component, target_component, reason) VALUES (?, ?, ?, ?)",
                (repo, source, target, reason)
            )
            conn.commit()
            return cur.lastrowid

    def get_component_links(self, repo: str, component: str) -> List[Dict[str, Any]]:
        """Retrieves bi-directional links involving this component inside the repository."""
        query = """
            SELECT id, source_component, target_component, reason, created_at 
            FROM component_links 
            WHERE repo = ? AND (source_component = ? OR target_component = ?)
            ORDER BY created_at DESC
        """
        with self.get_connection() as conn:
            rows = conn.execute(query, (repo, component, component)).fetchall()
            return [dict(row) for row in rows]

    def add_repo_link(self, source: str, target: str, reason: str) -> int:
        """Links repository A with repository B under a specific reason."""
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO repo_links (source_repo, target_repo, reason) VALUES (?, ?, ?)",
                (source, target, reason)
            )
            conn.commit()
            return cur.lastrowid

    def get_repo_links(self, repo: str) -> List[Dict[str, Any]]:
        """Retrieves bi-directional links involving this repository."""
        query = """
            SELECT id, source_repo, target_repo, reason, created_at 
            FROM repo_links 
            WHERE source_repo = ? OR target_repo = ?
            ORDER BY created_at DESC
        """
        with self.get_connection() as conn:
            rows = conn.execute(query, (repo, repo)).fetchall()
            return [dict(row) for row in rows]

    def get_lessons_by_tag(self, tag: str) -> List[Dict[str, Any]]:
        """
        Retrieves all lessons that match the specified tag, globally across all repos.
        Uses robust comma-separated matching to avoid partial substring overlap errors.
        """
        query = """
            SELECT id, repo, component, tech, title, tags, created_at, created, read, upvoted, SUBSTR(content, 1, 100) as preview
            FROM lessons 
            WHERE (',' || REPLACE(tags, ' ', '') || ',') LIKE ('%,' || ? || ',%')
            ORDER BY created_at DESC
        """
        normalized_tag = tag.strip().replace(" ", "")
        with self.get_connection() as conn:
            rows = conn.execute(query, (normalized_tag,)).fetchall()
            return [dict(row) for row in rows]

    def get_all_lessons(self) -> List[Dict[str, Any]]:
        """Retrieves all lessons stored globally across all scopes and repositories."""
        query = """
            SELECT id, repo, component, tech, title, tags, created_at, created, read, upvoted, SUBSTR(content, 1, 100) as preview
            FROM lessons 
            ORDER BY created_at DESC
        """
        with self.get_connection() as conn:
            rows = conn.execute(query).fetchall()
            return [dict(row) for row in rows]
