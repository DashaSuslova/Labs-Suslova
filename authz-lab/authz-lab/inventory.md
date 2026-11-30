# Инвентарь API

| Метод | Путь | Политика | Реализация | Обязательные проверки |
|---|---|---|---|---|
| POST | /login | публичный | login | учётные данные; безопасная выдача пользователя |
| GET | /users/me | любая аутентифицированная роль | get_me | идентичность берётся из токена; безопасная выдача |
| PATCH | /users/me | любая аутентифицированная роль | update_me | allowlist: name, bio |
| GET | /users | owner, manager | list_users | текущий tenant; безопасная выдача |
| GET | /users/{id} | owner/manager: свой tenant; member/guest: только себя | get_user | tenant + роль/сам пользователь; безопасная выдача |
| POST | /users | owner | create_user | tenant из токена; разрешённые роли |
| GET | /projects | любая аутентифицированная роль | list_projects | только видимые проекты |
| POST | /projects | owner, manager | create_project | tenant из токена; allowlist |
| GET | /projects/{id} | любая аутентифицированная роль | get_project | проверка видимости проекта |
| PATCH | /projects/{id} | owner, manager + видимый проект | update_project | видимость + роль + allowlist |
| PUT | /projects/{id} | owner, manager + видимый проект | replace_project | видимость + роль + allowlist |
| DELETE | /projects/{id} | owner + видимый проект | delete_project | видимость + роль |
| POST | /projects/{id}/members | owner, manager + видимый проект | add_project_member | видимость + пользователь из того же tenant |
| GET | /projects/{id}/tasks | любая роль + видимый проект | list_tasks | проверка видимости |
| POST | /projects/{id}/tasks | owner, manager, member + видимый проект | create_task | видимость + роль + исполнитель из того же tenant |
| GET | /tasks/{id} | любая роль + видимый проект задачи | get_task | tenant + видимость проекта |
| PATCH | /tasks/{id} | owner, manager; member если автор/исполнитель | update_task | видимость + роль + allowlist + проверка исполнителя/статуса |
| GET | /tasks/{id}/comments | любая роль + видимый проект задачи | list_comments | tenant + видимость проекта |
| POST | /tasks/{id}/comments | owner, manager, member + видимый проект | create_comment | видимость + роль + allowlist |
| GET | /reports/project/{id} | те же права, что и для проекта | project_report | tenant + видимость проекта |
| GET | /admin/stats | owner | admin_stats | только текущий tenant |