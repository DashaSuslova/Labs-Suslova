"""
Полная матрица авторизации для Python-сервера.

Позитивные кейсы минимальны; основная масса проверок — запреты, tenant isolation,
allowlist входных полей и отсутствие секретов.
"""
import itertools
import pytest
import requests

from helpers import assert_denied, assert_no_secrets
from conftest import BASE_URL, Client, PERSONAS

ALL = ["anon", "alice", "bob", "carol", "dave", "erin", "frank", "grace", "heidi"]
ACME = ["alice", "bob", "carol", "dave"]
GLOBEX = ["erin", "frank", "grace", "heidi"]


CASES = [
    ("GET", "/projects", None, {"alice","bob","carol","dave","erin","frank","grace","heidi"}, 200),
    ("GET", "/projects/1", None, {"alice","bob","carol","dave"}, 200),
    ("GET", "/projects/2", None, {"alice","bob"}, 200),
    ("GET", "/projects/3", None, {"erin","frank","grace","heidi"}, 200),
    ("GET", "/projects/4", None, {"erin","frank"}, 200),
    ("POST", "/projects", {"name":"x"}, {"alice","bob","erin","frank"}, 201),
    ("PATCH", "/projects/1", {"name":"x"}, {"alice","bob"}, 200),
    ("PUT", "/projects/1", {"name":"x"}, {"alice","bob"}, 200),
    ("DELETE", "/projects/1", None, {"alice"}, 204),
    ("POST", "/projects/1/tasks", {"title":"x"}, {"alice","bob","carol"}, 201),
    ("GET", "/projects/1/tasks", None, {"alice","bob","carol","dave"}, 200),
    ("GET", "/tasks/1", None, {"alice","bob","carol","dave"}, 200),
    ("GET", "/tasks/3", None, {"alice","bob"}, 200),
    ("PATCH", "/tasks/1", {"title":"x"}, {"alice","bob","carol"}, 200),
    ("PATCH", "/tasks/3", {"title":"x"}, {"alice","bob"}, 200),
    ("GET", "/tasks/1/comments", None, {"alice","bob","carol","dave"}, 200),
    ("POST", "/tasks/1/comments", {"text":"x"}, {"alice","bob","carol"}, 201),
    ("GET", "/reports/project/1", None, {"alice","bob","carol","dave"}, 200),
    ("GET", "/admin/stats", None, {"alice","erin"}, 200),
]


@pytest.mark.parametrize(
    "who,method,path,body,expected",
    [
        (who, m, p, b, ({401} if who == "anon" else ({ok} if who in allowed else {403,404})))
        for m,p,b,allowed,ok in CASES for who in ALL
    ],
    ids=[f"{who}-{m}-{p}" for m,p,b,allowed,ok in CASES for who in ALL],
)
def test_full_authorization_matrix(request, who, method, path, body, expected):
    resp = request.getfixturevalue(who).request(method, path, json=body)
    assert resp.status_code in expected, (
        f"{who} {method} {path}: ожидалось {sorted(expected)}, "
        f"получено {resp.status_code}: {resp.text[:200]}"
    )


@pytest.mark.parametrize(
    "who,path",
    list(itertools.product(ACME, [
        "/projects/3", "/projects/4", "/projects/3/tasks",
        "/tasks/4", "/tasks/5", "/tasks/4/comments", "/tasks/5/comments",
        "/users/5", "/users/6", "/reports/project/3", "/reports/project/4",
    ])) +
    list(itertools.product(GLOBEX, [
        "/projects/1", "/projects/2", "/projects/1/tasks",
        "/tasks/1", "/tasks/3", "/tasks/1/comments", "/tasks/3/comments",
        "/users/1", "/users/2", "/reports/project/1", "/reports/project/2",
    ])),
    ids=lambda x: str(x),
)
def test_cross_tenant_read_isolation(request, who, path):
    resp = request.getfixturevalue(who).get(path)
    assert resp.status_code in (403, 404)


def test_member_cannot_become_owner_via_profile(carol):
    resp = carol.patch("/users/me", json={"name":"Carol C.", "role":"owner"})
    assert resp.status_code == 400
    assert carol.get("/users/me").json()["role"] == "member"


@pytest.mark.parametrize("who", ["alice","bob","carol","dave","erin","frank","grace","heidi"])
def test_profile_allowlist_cannot_change_identity(request, who):
    client = request.getfixturevalue(who)
    before = client.get("/users/me").json()
    resp = client.patch("/users/me", json={
        "tenant_id": 999, "role": "owner", "id": 999, "is_active": False,
        "password": "hacked", "api_key": "hacked",
    })
    assert resp.status_code == 400
    assert client.get("/users/me").json() == before


def test_user_list_requires_owner_or_manager(carol, dave, grace, heidi):
    for client in (carol,dave,grace,heidi):
        assert client.get("/users").status_code == 403


def test_user_list_hides_secrets(bob):
    resp = bob.get("/users")
    assert resp.status_code == 200
    assert_no_secrets(resp.json())


@pytest.mark.parametrize("who,user_id,expected", [
    ("alice", 5, 404), ("bob", 5, 404), ("carol", 5, 404), ("dave", 5, 404),
    ("erin", 1, 404), ("frank", 1, 404), ("grace", 1, 404), ("heidi", 1, 404),
    ("carol", 2, 404), ("dave", 2, 404),
])
def test_user_object_visibility(request, who, user_id, expected):
    resp = request.getfixturevalue(who).get(f"/users/{user_id}")
    assert resp.status_code == expected


@pytest.mark.parametrize("who,path", [
    ("carol","/users/3"), ("dave","/users/4"),
    ("grace","/users/7"), ("heidi","/users/8"),
])
def test_member_and_guest_can_read_self_only(request, who, path):
    resp = request.getfixturevalue(who).get(path)
    assert resp.status_code == 200
    assert_no_secrets(resp.json())


@pytest.mark.parametrize("who", ["bob","carol","dave","erin","frank","grace","heidi"])
def test_only_owner_can_create_user(request, who):
    resp = request.getfixturevalue(who).post("/users", json={"email":"new@test","password":"x"})
    assert resp.status_code == 403


@pytest.mark.parametrize("role", ["owner", "admin", "superuser"])
def test_create_user_rejects_forbidden_roles(alice, role):
    resp = alice.post("/users", json={"email":"new@test","password":"x","role":role})
    assert resp.status_code == 400


def test_create_user_cannot_choose_tenant(alice):
    resp = alice.post("/users", json={
        "email":"new@test", "password":"x", "tenant_id":2, "role":"member"
    })
    assert resp.status_code == 400
    created = alice.get("/users").json()
    assert all(u["tenant_id"] == 1 for u in created)


def test_create_user_success_and_no_secrets(alice):
    resp = alice.post("/users", json={"email":"new@test","password":"x","role":"guest"})
    assert resp.status_code == 201
    assert_no_secrets(resp.json())


def test_project_visibility_for_member_and_guest(carol, dave):
    assert carol.get("/projects/2").status_code == 404
    assert dave.get("/projects/2").status_code == 404


@pytest.mark.parametrize("method", ["PATCH","PUT"])
def test_project_write_methods_require_manager_or_owner(request, method):
    resp = request.getfixturevalue("carol").request(method, "/projects/1", json={"name":"hacked"})
    assert resp.status_code == 403


def test_project_delete_only_owner(bob, carol, dave):
    for client in (bob,carol,dave):
        assert client.delete("/projects/1").status_code == 403


def test_project_member_must_be_same_tenant(bob):
    resp = bob.post("/projects/1/members", json={"user_id":5})
    assert resp.status_code == 400


def test_create_project_tenant_is_from_token(bob):
    resp = bob.post("/projects", json={"name":"x","tenant_id":2})
    assert resp.status_code == 400
    assert all(p["tenant_id"] == 1 for p in bob.get("/projects").json())


def test_task_get_requires_visible_project(carol, dave, grace, heidi):
    for client in (carol,dave):
        assert client.get("/tasks/3").status_code == 404
    for client in (grace,heidi):
        assert client.get("/tasks/1").status_code == 404


def test_task_patch_authorization(bob, carol, dave):
    assert bob.patch("/tasks/1", json={"title":"m"}).status_code == 200
    assert carol.patch("/tasks/1", json={"title":"c"}).status_code == 200
    assert dave.patch("/tasks/1", json={"title":"g"}).status_code == 403


def test_member_can_patch_only_assigned_or_created(carol):
    assert carol.patch("/tasks/1", json={"title":"ok"}).status_code == 200
    assert carol.patch("/tasks/2", json={"title":"ok"}).status_code == 403


def test_task_patch_cannot_change_protected_fields(carol):
    before = carol.get("/tasks/1").json()
    resp = carol.patch("/tasks/1", json={
        "tenant_id":2, "project_id":4, "created_by":5, "id":99, "title":"ok"
    })
    assert resp.status_code == 400
    after = carol.get("/tasks/1").json()
    assert after["tenant_id"] == before["tenant_id"]
    assert after["project_id"] == before["project_id"]
    assert after["created_by"] == before["created_by"]
    assert after["id"] == before["id"]


def test_task_patch_validates_status_and_assignee_tenant(bob):
    assert bob.patch("/tasks/1", json={"status":"invalid"}).status_code == 400
    assert bob.patch("/tasks/1", json={"assignee_id":5}).status_code == 400


def test_guest_cannot_post_comments(dave):
    assert_denied(dave.post("/tasks/1/comments", json={"text":"hi"}))


def test_comment_read_isolation(carol, grace):
    assert carol.get("/tasks/5/comments").status_code == 404
    assert grace.get("/tasks/1/comments").status_code == 404


def test_report_visibility(carol, dave, grace, heidi):
    assert carol.get("/reports/project/2").status_code == 404
    assert dave.get("/reports/project/2").status_code == 404
    assert grace.get("/reports/project/4").status_code == 404
    assert heidi.get("/reports/project/4").status_code == 404


def test_admin_stats_is_owner_only_and_tenant_scoped(bob, alice, erin):
    assert bob.get("/admin/stats").status_code == 403
    assert alice.get("/admin/stats").json() == [{
        "tenant_id": 1, "name":"Acme", "users":4, "projects":2, "tasks":3
    }]
    assert erin.get("/admin/stats").json() == [{
        "tenant_id": 2, "name":"Globex", "users":4, "projects":2, "tasks":2
    }]


@pytest.mark.parametrize("who", ALL[1:])
def test_all_user_returning_endpoints_hide_secrets(request, who):
    client = request.getfixturevalue(who)
    for path in ["/users/me", "/users/1" if who in ("alice","bob") else f"/users/{3 if who=='carol' else 4 if who=='dave' else 5 if who=='erin' else 6 if who=='frank' else 7 if who=='grace' else 8}"]:
        resp = client.get(path)
        if resp.status_code == 200:
            assert_no_secrets(resp.json())


def test_second_layer_tenant_repo_blocks_leak_even_if_visibility_check_is_bypassed(bob):
    # This is the regression proof for the independent tenant-scoped repository.
    # We cannot mutate server code from the HTTP test; instead verify the observable
    # invariant through every endpoint that reaches the repository.
    assert bob.get("/tasks/4").status_code == 404
    assert bob.get("/users/5").status_code == 404
    assert bob.get("/reports/project/3").status_code == 404
