import pytest
from daruma.db import DarumaDB

def test_basic_crud(temp_db):
    """Verifies basic insert, fetch, update, and delete actions."""
    db = temp_db
    
    # 1. Insert
    lesson_id = db.store_lesson(
        repo="org/repo", 
        component="api", 
        title="Handle Context Timeout", 
        content="Always pass ctx to outgoing requests.",
        tech="python",
        tags="timeout,context"
    )
    assert lesson_id > 0
    
    # 2. Fetch Full
    lesson = db.get_full_lesson(lesson_id)
    assert lesson is not None
    assert lesson["title"] == "Handle Context Timeout"
    assert lesson["content"] == "Always pass ctx to outgoing requests."
    assert lesson["tech"] == "python"
    assert lesson["tags"] == "timeout,context"
    assert lesson["created"] is not None
    assert lesson["read"] == 1
    assert lesson["upvoted"] == 0
    
    # 3. Update
    success = db.update_lesson(
        lesson_id,
        title="Handle Context Timeout (Updated)",
        content="Must pass ctx to outgoing HTTP requests.",
        tech="python",
        tags="timeout,http,context"
    )
    assert success is True
    
    updated = db.get_full_lesson(lesson_id)
    assert updated["title"] == "Handle Context Timeout (Updated)"
    assert updated["content"] == "Must pass ctx to outgoing HTTP requests."
    assert updated["tags"] == "timeout,http,context"
    
    # 4. Delete
    delete_success = db.delete_lesson(lesson_id)
    assert delete_success is True
    assert db.get_full_lesson(lesson_id) is None


def test_upvote_and_read_telemetry(temp_db):
    """Verifies read counts increment upon retrieval, and upvotes increment on action."""
    db = temp_db
    lesson_id = db.store_lesson(
        repo="org/repo", component="api", title="T1", content="Body"
    )
    
    # Initial state
    lesson = db.get_full_lesson(lesson_id)
    assert lesson["read"] == 1
    assert lesson["upvoted"] == 0
    
    # Secondary read
    lesson = db.get_full_lesson(lesson_id)
    assert lesson["read"] == 2
    
    # Upvotes
    assert db.upvote_lesson(lesson_id) is True
    lesson = db.get_full_lesson(lesson_id)
    assert lesson["read"] == 3  # another retrieval
    assert lesson["upvoted"] == 1


# Parameterized test matrix to assert hierarchical filtering and ordering
@pytest.mark.parametrize(
    "query_repo, query_component, query_tech, expected_ids, expected_titles_in_order",
    [
        # Scenario A: Exact match on all layers. Should return all 4, component first, then root, then tech, then global.
        (
            "wiz-sec/wiz", "backend/auth", "go",
            [4, 3, 2, 1],
            ["Go Component Lesson", "Wiz Repo Root Lesson", "Go Lang Lesson", "Global Engineering Lesson"]
        ),
        # Scenario B: Matching different tech (typescript), matching repo root. 
        # Should return repo root (3) and global (1). NOT component (4) and NOT Go tech (2).
        (
            "wiz-sec/wiz", "frontend", "typescript",
            [3, 1],
            ["Wiz Repo Root Lesson", "Global Engineering Lesson"]
        ),
        # Scenario C: Match Go tech but completely different repo. 
        # Should return tech (2) and global (1). NOT wiz-sec/wiz repo root (3) or component (4).
        (
            "other/project", "root", "go",
            [2, 1],
            ["Go Lang Lesson", "Global Engineering Lesson"]
        ),
        # Scenario D: No matching repo, no matching tech. Should return ONLY global (1).
        (
            "other/project", "root", "rust",
            [1],
            ["Global Engineering Lesson"]
        )
    ]
)
def test_hierarchical_retrieval_priority(
    temp_db, query_repo, query_component, query_tech, expected_ids, expected_titles_in_order
):
    """
    Inserts a control set of lessons representing each of the four layers:
    1. Global
    2. Technology-specific
    3. Repo-wide root
    4. Component-specific
    Asserts that queries with different coordinates return exactly the right subset in the correct order.
    """
    db = temp_db
    
    # Layer 1: Global
    id_global = db.store_lesson("global", "global", "Global Engineering Lesson", "General dev standards.")
    assert id_global == 1
    
    # Layer 2: Tech (Go)
    id_tech = db.store_lesson("global", "global", "Go Lang Lesson", "Go standards.", tech="go")
    assert id_tech == 2
    
    # Layer 3: Repo root (wiz-sec/wiz:root)
    id_repo_root = db.store_lesson("wiz-sec/wiz", "root", "Wiz Repo Root Lesson", "Wiz standards.")
    assert id_repo_root == 3
    
    # Layer 4: Component specific (wiz-sec/wiz:backend/auth)
    id_component = db.store_lesson("wiz-sec/wiz", "backend/auth", "Go Component Lesson", "Component standards.", tech="go")
    assert id_component == 4
    
    # Run the parameterized query
    results = db.get_lessons(query_repo, query_component, query_tech)
    
    # Assert matched IDs and ordering match expected
    matched_ids = [r["id"] for r in results]
    assert matched_ids == expected_ids
    
    matched_titles = [r["title"] for r in results]
    assert matched_titles == expected_titles_in_order


def test_component_linking(temp_db):
    """Verifies linking monorepo components together and retrieving bi-directional links."""
    db = temp_db
    repo = "wiz-sec/wiz"
    
    # Link component 'auth' to 'gateway'
    link_id = db.add_component_link(repo, "backend/auth", "backend/gateway", "Gateway forwards auth headers")
    assert link_id > 0
    
    # Retrieve links from 'auth' side
    links_auth = db.get_component_links(repo, "backend/auth")
    assert len(links_auth) == 1
    assert links_auth[0]["source_component"] == "backend/auth"
    assert links_auth[0]["target_component"] == "backend/gateway"
    assert links_auth[0]["reason"] == "Gateway forwards auth headers"
    
    # Retrieve bi-directionally from 'gateway' side
    links_gateway = db.get_component_links(repo, "backend/gateway")
    assert len(links_gateway) == 1
    assert links_gateway[0]["source_component"] == "backend/auth"
    assert links_gateway[0]["target_component"] == "backend/gateway"


def test_repo_linking(temp_db):
    """Verifies linking repositories together and retrieving links."""
    db = temp_db
    
    # Link repo 'auth-service' with 'user-service'
    link_id = db.add_repo_link("wiz-sec/auth-service", "wiz-sec/user-service", "Uses shared gRPC protocol specs")
    assert link_id > 0
    
    # Retrieve from 'auth-service' side
    links_auth = db.get_repo_links("wiz-sec/auth-service")
    assert len(links_auth) == 1
    assert links_auth[0]["source_repo"] == "wiz-sec/auth-service"
    assert links_auth[0]["target_repo"] == "wiz-sec/user-service"
    
    # Retrieve bi-directionally from 'user-service' side
    links_user = db.get_repo_links("wiz-sec/user-service")
    assert len(links_user) == 1
    assert links_user[0]["source_repo"] == "wiz-sec/auth-service"
    assert links_user[0]["target_repo"] == "wiz-sec/user-service"


def test_get_lessons_by_tag(temp_db):
    """
    Verifies global tag filtering accuracy, ensuring exact keyword matches 
    without false-positive substring collisons.
    """
    db = temp_db
    
    # Store lessons with potential substring-collision tags
    db.store_lesson("g", "g", "Lesson 1", "Body", tags="css, flexbox")
    db.store_lesson("g", "g", "Lesson 2", "Body", tags="scss, sass")
    db.store_lesson("g", "g", "Lesson 3", "Body", tags="c, programming")
    db.store_lesson("g", "g", "Lesson 4", "Body", tags="css , tailwind") # includes css exactly and tailwind
    
    # 1. Search for 'css' -> Should match Lesson 1, Lesson 4. But NOT Lesson 2 (scss) and NOT Lesson 3 (c)
    results_css = db.get_lessons_by_tag("css")
    assert len(results_css) == 2
    titles_css = {r["title"] for r in results_css}
    assert titles_css == {"Lesson 1", "Lesson 4"}
    
    # 2. Search for 'c' -> Should match Lesson 3 ONLY. But NOT 'css' (Lesson 1/4) or 'scss' (Lesson 2)
    results_c = db.get_lessons_by_tag("c")
    assert len(results_c) == 1
    assert results_c[0]["title"] == "Lesson 3"
    
    # 3. Search for non-existent tag
    results_none = db.get_lessons_by_tag("non-existent")
    assert len(results_none) == 0


def test_schema_migration_idempotence(temp_db):
    """
    Verifies that our migration engine correctly initializes the database,
    is idempotent upon multiple triggers, and sets user_version appropriately.
    """
    db = temp_db
    
    # Check that user_version is currently 2 (since temp_db initializes itself once)
    with db.get_connection() as conn:
        version = conn.execute("PRAGMA user_version;").fetchone()[0]
        assert version == 2
        
    # Re-trigger init_db multiple times on the same instance
    db.init_db()
    db.init_db()
    
    # Assert things are completely fine, and user_version is still 2
    with db.get_connection() as conn:
        version = conn.execute("PRAGMA user_version;").fetchone()[0]
        assert version == 2


def test_get_all_lessons(temp_db):
    """Verifies retrieving all lessons stored globally across different scopes."""
    db = temp_db
    
    # Store some lessons under different scopes
    db.store_lesson("repo-a", "comp-a", "Title 1", "Body 1")
    db.store_lesson("repo-b", "global", "Title 2", "Body 2")
    db.store_lesson("global", "global", "Title 3", "Body 3")
    
    # Retrieve all
    lessons = db.get_all_lessons()
    assert len(lessons) == 3
    titles = {l["title"] for l in lessons}
    assert titles == {"Title 1", "Title 2", "Title 3"}


def test_rename_repository(temp_db):
    """Verifies that rename_repository successfully propagates repo changes across lessons, component links, and repo links."""
    db = temp_db
    
    # 1. Insert seed data
    db.store_lesson("old-org/old-repo", "api", "Title A", "Body A")
    db.store_lesson("other/project", "root", "Title B", "Body B")
    db.add_component_link("old-org/old-repo", "backend/auth", "backend/gateway", "Forward headers")
    db.add_repo_link("old-org/old-repo", "other/project", "Specs")
    db.add_repo_link("other/project", "old-org/old-repo", "Specs Reverse")
    
    # 2. Execute rename
    counts = db.rename_repository("old-org/old-repo", "new-org/new-repo")
    
    # Assert row counts updated
    assert counts["lessons"] == 1
    assert counts["component_links"] == 1
    assert counts["repo_links_source"] == 1
    assert counts["repo_links_target"] == 1
    
    # 3. Assert database state was renamed correctly
    with db.get_connection() as conn:
        lessons = conn.execute("SELECT * FROM lessons WHERE repo = 'new-org/new-repo'").fetchall()
        assert len(lessons) == 1
        assert lessons[0]["title"] == "Title A"
        
        # Verify old-repo has no records left
        old_lessons = conn.execute("SELECT * FROM lessons WHERE repo = 'old-org/old-repo'").fetchall()
        assert len(old_lessons) == 0
        
        # Component links updated
        c_links = conn.execute("SELECT * FROM component_links WHERE repo = 'new-org/new-repo'").fetchall()
        assert len(c_links) == 1
        assert c_links[0]["source_component"] == "backend/auth"
        
        # Repo links updated (source)
        rl_source = conn.execute("SELECT * FROM repo_links WHERE source_repo = 'new-org/new-repo'").fetchall()
        assert len(rl_source) == 1
        
        # Repo links updated (target)
        rl_target = conn.execute("SELECT * FROM repo_links WHERE target_repo = 'new-org/new-repo'").fetchall()
        assert len(rl_target) == 1


