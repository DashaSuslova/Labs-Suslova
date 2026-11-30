"""
Безопасная версия учебного мультитенантного API.
"""
import functools
import os
import secrets
from flask import Flask, g, jsonify, request

app = Flask(__name__)

ROLES = ("owner", "manager", "member", "guest")
STATUSES = ("todo", "in_progress", "done")
TENANTS, USERS, PROJECTS, TASKS, COMMENTS, TOKENS, _ids = {}, {}, {}, {}, {}, {}, {}

# --------------------------------------------------------------------------
# Хранилище в памяти
# --------------------------------------------------------------------------

def next_id(kind):
    _ids[kind] = _ids.get(kind, 0) + 1
    return _ids[kind]


def seed():
    for d in (TENANTS, USERS, PROJECTS, TASKS, COMMENTS, TOKENS, _ids):
        d.clear()
    TENANTS.update({1: {"id": 1, "name": "Acme"}, 2: {"id": 2, "name": "Globex"}})

    def add_user(tenant_id, email, name, role, bio):
        uid = next_id("user")
        USERS[uid] = {
            "id": uid, "tenant_id": tenant_id, "email": email, "name": name,
            "role": role, "bio": bio, "is_active": True,
            "password": "password123",
            "api_key": "sk-" + email.split("@")[0] + "-" + str(uid * 7919),
        }

    add_user(1, "alice@acme.test", "Alice", "owner", "Основательница Acme")
    add_user(1, "bob@acme.test", "Bob", "manager", "Руководитель проектов")
    add_user(1, "carol@acme.test", "Carol", "member", "Дизайнер")
    add_user(1, "dave@acme.test", "Dave", "guest", "Внешний консультант")
    add_user(2, "erin@globex.test", "Erin", "owner", "Основательница Globex")
    add_user(2, "frank@globex.test", "Frank", "manager", "Менеджер")
    add_user(2, "grace@globex.test", "Grace", "member", "Разработчица")
    add_user(2, "heidi@globex.test", "Heidi", "guest", "Аудитор")

    def add_project(tenant_id, name, description, owner_id, member_ids):
        pid = next_id("project")
        PROJECTS[pid] = {
            "id": pid, "tenant_id": tenant_id, "name": name,
            "description": description, "owner_id": owner_id,
            "member_ids": list(member_ids),
        }

    add_project(1, "Website redesign", "Новый сайт компании", 2, [3, 4])
    add_project(1, "Internal audit", "Закрытый внутренний аудит", 1, [])
    add_project(2, "Mobile app", "Мобильное приложение Globex", 6, [7, 8])
    add_project(2, "Secret merger", "Конфиденциальная сделка", 5, [])

    def add_task(tenant_id, project_id, title, description, assignee_id, created_by):
        tid = next_id("task")
        TASKS[tid] = {
            "id": tid, "tenant_id": tenant_id, "project_id": project_id,
            "title": title, "description": description, "status": "todo",
            "assignee_id": assignee_id, "created_by": created_by,
        }

    add_task(1, 1, "Design homepage", "Макет главной страницы", 3, 2)
    add_task(1, 1, "Write copy", "Тексты для сайта", None, 2)
    add_task(1, 2, "Review expenses", "Проверить расходы за квартал", 2, 1)
    add_task(2, 3, "Build login screen", "Экран входа", 7, 6)
    add_task(2, 4, "Prepare term sheet", "Условия сделки", 6, 5)

    def add_comment(tenant_id, task_id, author_id, text):
        cid = next_id("comment")
        COMMENTS[cid] = {"id": cid, "tenant_id": tenant_id, "task_id": task_id,
                         "author_id": author_id, "text": text}

    add_comment(1, 1, 3, "Черновик готов")
    add_comment(1, 3, 2, "Нужны чеки")
    add_comment(2, 5, 5, "Строго конфиденциально")


seed()

# --------------------------------------------------------------------------
# Вспомогательные функции
# --------------------------------------------------------------------------

def error(status, message):
    return jsonify({"error": message}), status


def json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None



POLICY_ATTR = "_policy"


def policy(*roles, public=False):
    """Явная политика маршрута. Пустой roles = любая аутентифицированная роль."""
    def deco(fn):
        setattr(fn, POLICY_ATTR, {"roles": frozenset(roles), "public": public})
        return fn
    return deco


def login_required(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return error(401, "authentication required")
        user = USERS.get(TOKENS.get(header[7:]))
        if user is None or not user["is_active"]:
            return error(401, "invalid token")
        g.user = user
        return fn(*args, **kwargs)
    return wrapper


def enforce_policy(fn):
    p = getattr(fn, POLICY_ATTR, None)
    if p is None:
        raise RuntimeError(f"маршрут без политики: {fn.__name__}")
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if p["public"]:
            return fn(*args, **kwargs)
        user = getattr(g, "user", None)
        if user is None:
            return error(401, "authentication required")
        if p["roles"] and user["role"] not in p["roles"]:
            return error(403, "forbidden")
        return fn(*args, **kwargs)
    setattr(wrapper, POLICY_ATTR, p)
    return wrapper


def protect(fn):
    # Декораторы применяются снизу вверх: login_required сначала устанавливает identity,
    # затем enforce_policy применяет обязательную policy.
    return enforce_policy(login_required(fn))


def check_all_routes_have_policy(flask_app):
    missing = []
    for rule in flask_app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        fn = flask_app.view_functions[rule.endpoint]
        if not hasattr(fn, POLICY_ATTR):
            methods = sorted(rule.methods - {"HEAD", "OPTIONS"})
            missing.append(f"{methods} {rule.rule}")
    if missing:
        raise RuntimeError("маршруты без политики доступа: " + ", ".join(missing))


class TenantRepo:
    """Единственный tenant-scoped путь к данным из обработчиков."""

    def __init__(self, tenant_id):
        self._tenant_id = tenant_id

    def users(self):
        return [u for u in USERS.values() if u["tenant_id"] == self._tenant_id]

    def user(self, user_id):
        u = USERS.get(user_id)
        return u if u and u["tenant_id"] == self._tenant_id else None

    def projects(self):
        return [p for p in PROJECTS.values() if p["tenant_id"] == self._tenant_id]

    def project(self, project_id):
        p = PROJECTS.get(project_id)
        return p if p and p["tenant_id"] == self._tenant_id else None

    def task(self, task_id):
        t = TASKS.get(task_id)
        return t if t and t["tenant_id"] == self._tenant_id else None

    def tasks_for_project(self, project_id):
        return [t for t in TASKS.values()
                if t["tenant_id"] == self._tenant_id and t["project_id"] == project_id]

    def comments_for_task(self, task_id):
        return [c for c in COMMENTS.values()
                if c["tenant_id"] == self._tenant_id and c["task_id"] == task_id]

    def report_project(self, project_id):
        p = self.project(project_id)
        if p is None:
            return None
        tasks = self.tasks_for_project(project_id)
        by_status = {s: 0 for s in STATUSES}
        assignees = set()
        for t in tasks:
            by_status[t["status"]] = by_status.get(t["status"], 0) + 1
            if t["assignee_id"] is not None:
                a = self.user(t["assignee_id"])
                if a:
                    assignees.add(a["name"])
        return {
            "project": p["name"], "description": p["description"],
            "tenant_id": p["tenant_id"], "task_count": len(tasks),
            "by_status": by_status, "assignees": sorted(assignees),
        }


def repo():
    return TenantRepo(g.user["tenant_id"])


def can_see_project(user, project):
    if project is None or project["tenant_id"] != user["tenant_id"]:
        return False
    if user["role"] in ("owner", "manager"):
        return True
    return user["id"] in project["member_ids"]

# --------------------------------------------------------------------------
# Сервис отчётов (используется эндпоинтом /reports/...)
# --------------------------------------------------------------------------

def visible_project(project_id):
    p = repo().project(project_id)
    return p if p and can_see_project(g.user, p) else None


def user_out(u):
    return {
        "id": u["id"], "tenant_id": u["tenant_id"], "name": u["name"],
        "email": u["email"], "role": u["role"], "bio": u["bio"],
        "is_active": u["is_active"],
    }


def reject_unknown(data, allowed):
    extra = set(data) - set(allowed)
    if extra:
        return error(400, f"unknown fields: {sorted(extra)}")
    return None

# --------------------------------------------------------------------------
# Служебное (вне рамок аудита)
# --------------------------------------------------------------------------

@app.get("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.post("/_reset")
def reset():
    if os.environ.get("LAB_RESET") == "0":
        return error(404, "not found")
    seed()
    return jsonify({"status": "reset"})

# --------------------------------------------------------------------------
# Аутентификация и пользователи
# --------------------------------------------------------------------------

@app.post("/login")
@policy(public=True)
def login():
    data = json_body()
    if data is None:
        return error(400, "json object expected")
    for user in USERS.values():
        if user["email"] == data.get("email") and user["password"] == data.get("password"):
            token = secrets.token_hex(16)
            TOKENS[token] = user["id"]
            return jsonify({"token": token, "user": user_out(user)})
    return error(401, "invalid credentials")


@app.get("/users/me")
@protect
@policy()
def get_me():
    return jsonify(user_out(g.user))

## f-01 менялась роль 

@app.patch("/users/me")
@protect
@policy()
def update_me():
    data = json_body()
    if data is None:
        return error(400, "json object expected")
    denied = reject_unknown(data, {"name", "bio"})
    if denied:
        return denied
    for field in ("name", "bio"):
        if field in data:
            g.user[field] = data[field]
    return jsonify(user_out(g.user))

## f-06 раскрытие паролей

@app.get("/users")
@protect
@policy("owner", "manager")
def list_users():
    users = sorted(repo().users(), key=lambda u: u["id"])
    return jsonify([user_out(u) for u in users])

## f-05 чужой профиль

@app.get("/users/<int:user_id>")
@protect
@policy()
def get_user(user_id):
    u = repo().user(user_id)
    if u is None:
        return error(404, "not found")
    if g.user["role"] not in ("owner", "manager") and u["id"] != g.user["id"]:
        return error(404, "not found")
    return jsonify(user_out(u))

## f-10 создание пользователя с role=owner

@app.post("/users")
@protect
@policy("owner")
def create_user():
    data = json_body()
    if data is None:
        return error(400, "json object expected")
    denied = reject_unknown(data, {"email", "name", "role", "password"})
    if denied:
        return denied
    if not data.get("email") or not data.get("password"):
        return error(400, "email and password required")
    role = data.get("role", "member")
    if role not in ("manager", "member", "guest"):
        return error(400, "invalid role")
    uid = next_id("user")
    user = {
        "id": uid, "tenant_id": g.user["tenant_id"], "email": data["email"],
        "name": data.get("name", data["email"]), "role": role, "bio": "",
        "is_active": True, "password": data["password"],
        "api_key": "sk-" + secrets.token_hex(8),
    }
    USERS[uid] = user
    return jsonify(user_out(user)), 201

# --------------------------------------------------------------------------
# Проекты
# -------------------------------------------------------------------------

@app.get("/projects")
@protect
@policy()
def list_projects():
    projects = [p for p in repo().projects() if can_see_project(g.user, p)]
    return jsonify(sorted(projects, key=lambda p: p["id"]))

## f-11 создание проекта в чужом тенант

@app.post("/projects")
@protect
@policy("owner", "manager")
def create_project():
    data = json_body()
    if data is None or not data.get("name"):
        return error(400, "name required")
    denied = reject_unknown(data, {"name", "description"})
    if denied:
        return denied
    pid = next_id("project")
    project = {
        "id": pid, "tenant_id": g.user["tenant_id"], "name": data["name"],
        "description": data.get("description", ""), "owner_id": g.user["id"],
        "member_ids": [],
    }
    PROJECTS[pid] = project
    return jsonify(project), 201

## f-02 доступ к чужому проекту
@app.get("/projects/<int:project_id>")
@protect
@policy()
def get_project(project_id):
    project = visible_project(project_id)
    if project is None:
        return error(404, "not found")
    return jsonify(project)


@app.patch("/projects/<int:project_id>")
@protect
@policy("owner", "manager")
def update_project(project_id):
    project = visible_project(project_id)
    if project is None:
        return error(404, "not found")
    data = json_body()
    if data is None:
        return error(400, "json object expected")
    denied = reject_unknown(data, {"name", "description"})
    if denied:
        return denied
    for field in ("name", "description"):
        if field in data:
            project[field] = data[field]
    return jsonify(project)

## f-08 обход авторизации через PUT/projects/<id>

@app.put("/projects/<int:project_id>")
@protect
@policy("owner", "manager")
def replace_project(project_id):
    project = visible_project(project_id)
    if project is None:
        return error(404, "not found")
    data = json_body()
    if data is None or "name" not in data:
        return error(400, "name required")
    denied = reject_unknown(data, {"name", "description"})
    if denied:
        return denied
    project["name"] = data["name"]
    project["description"] = data.get("description", "")
    return jsonify(project)

## f-03 удаление чужого проекта

@app.delete("/projects/<int:project_id>")
@protect
@policy("owner")
def delete_project(project_id):
    project = visible_project(project_id)
    if project is None:
        return error(404, "not found")
    for tid in [t["id"] for t in repo().tasks_for_project(project_id)]:
        for cid in [c["id"] for c in repo().comments_for_task(tid)]:
            del COMMENTS[cid]
        del TASKS[tid]
    del PROJECTS[project_id]
    return "", 204

## f-12 добавление пользователя из другого тенант в проект

@app.post("/projects/<int:project_id>/members")
@protect
@policy("owner", "manager")
def add_project_member(project_id):
    project = visible_project(project_id)
    if project is None:
        return error(404, "not found")
    data = json_body()
    if data is None:
        return error(400, "json object expected")
    denied = reject_unknown(data, {"user_id"})
    if denied:
        return denied
    user_id = data.get("user_id")
    if user_id not in USERS:
        return error(400, "valid user_id required")
    if repo().user(user_id) is None:
        return error(400, "user must belong to current tenant")
    if user_id not in project["member_ids"]:
        project["member_ids"].append(user_id)
    return jsonify(project)

# --------------------------------------------------------------------------
# Задачи
# --------------------------------------------------------------------------

@app.get("/projects/<int:project_id>/tasks")
@protect
@policy()
def list_tasks(project_id):
    project = visible_project(project_id)
    if project is None:
        return error(404, "not found")
    tasks = repo().tasks_for_project(project_id)
    return jsonify(sorted(tasks, key=lambda t: t["id"]))


@app.post("/projects/<int:project_id>/tasks")
@protect
@policy("owner", "manager", "member")
def create_task(project_id):
    project = visible_project(project_id)
    if project is None:
        return error(404, "not found")
    data = json_body()
    if data is None or not data.get("title"):
        return error(400, "title required")
    denied = reject_unknown(data, {"title", "description", "assignee_id"})
    if denied:
        return denied
    assignee_id = data.get("assignee_id")
    if assignee_id is not None and repo().user(assignee_id) is None:
        return error(400, "invalid assignee")
    tid = next_id("task")
    task = {
        "id": tid, "tenant_id": project["tenant_id"], "project_id": project_id,
        "title": data["title"], "description": data.get("description", ""),
        "status": "todo", "assignee_id": assignee_id, "created_by": g.user["id"],
    }
    TASKS[tid] = task
    return jsonify(task), 201

## f-04 чужие задачи

@app.get("/tasks/<int:task_id>")
@protect
@policy()
def get_task(task_id):
    task = repo().task(task_id)
    if task is None:
        return error(404, "not found")
    if visible_project(task["project_id"]) is None:
        return error(404, "not found")
    return jsonify(task)

## f-13 изм чужих задач

@app.patch("/tasks/<int:task_id>")
@protect
@policy()
def update_task(task_id):
    task = repo().task(task_id)
    if task is None or visible_project(task["project_id"]) is None:
        return error(404, "not found")
    if g.user["role"] == "guest":
        return error(403, "forbidden")
    if g.user["role"] == "member" and g.user["id"] not in (task["assignee_id"], task["created_by"]):
        return error(403, "forbidden")
    data = json_body()
    if data is None:
        return error(400, "json object expected")
    denied = reject_unknown(data, {"title", "description", "status", "assignee_id"})
    if denied:
        return denied
    if "status" in data and data["status"] not in STATUSES:
        return error(400, "invalid status")
    if "assignee_id" in data:
        aid = data["assignee_id"]
        if aid is not None and repo().user(aid) is None:
            return error(400, "invalid assignee")
    for field in ("title", "description", "status", "assignee_id"):
        if field in data:
            task[field] = data[field]
    return jsonify(task)

# --------------------------------------------------------------------------
# Комментарии
# --------------------------------------------------------------------------

@app.get("/tasks/<int:task_id>/comments")
@protect
@policy()
def list_comments(task_id):
    task = repo().task(task_id)
    if task is None or visible_project(task["project_id"]) is None:
        return error(404, "not found")
    return jsonify(sorted(repo().comments_for_task(task_id), key=lambda c: c["id"]))

## f-07 quest создавал комментарии
@app.post("/tasks/<int:task_id>/comments")
@protect
@policy("owner", "manager", "member")
def create_comment(task_id):
    task = repo().task(task_id)
    if task is None or visible_project(task["project_id"]) is None:
        return error(404, "not found")
    data = json_body()
    if data is None:
        return error(400, "json object expected")
    denied = reject_unknown(data, {"text"})
    if denied:
        return denied
    if not data.get("text"):
        return error(400, "text required")
    cid = next_id("comment")
    comment = {
        "id": cid, "tenant_id": task["tenant_id"], "task_id": task_id,
        "author_id": g.user["id"], "text": data["text"],
    }
    COMMENTS[cid] = comment
    return jsonify(comment), 201

# --------------------------------------------------------------------------
# Отчёты и администрирование
# --------------------------------------------------------------------------

@app.get("/reports/project/<int:project_id>")
@protect
@policy()
def project_report(project_id):
    project = visible_project(project_id)
    if project is None:
        return error(404, "not found")
    report = repo().report_project(project_id)
    if report is None:
        return error(404, "not found")
    return jsonify(report)

## f-09 создание пользователя f-14 раскрытие данных через отчеты

@app.get("/admin/stats")
@protect
@policy("owner")
def admin_stats():
    tid = g.user["tenant_id"]
    tenant = TENANTS[tid]
    return jsonify([{
        "tenant_id": tid, "name": tenant["name"],
        "users": sum(1 for u in repo().users()),
        "projects": sum(1 for p in repo().projects()),
        "tasks": sum(1 for t in TASKS.values() if t["tenant_id"] == tid),
    }])


# Health/reset are explicitly out of audit, but must still be policy-annotated.
@policy(public=True)
def _health_policy_marker():
    return None


# Validate all application routes at import/startup, excluding service endpoints.
# Public service endpoints are explicitly marked below by assigning the policy to
# the actual view functions so startup validation remains fail-closed.
app.view_functions["healthz"]._policy = {"roles": frozenset(), "public": True}
app.view_functions["reset"]._policy = {"roles": frozenset(), "public": True}
check_all_routes_have_policy(app)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8000")), debug=False)
