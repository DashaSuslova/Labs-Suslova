# Матрица авторизации

Обозначения: `200/201/204` = операция разрешена; `403/404` = доступ запрещён; для неавторизованного пользователя — `401`.

| Операция | Кто имеет доступ | Успех |
|---|---|---:|
| GET /users/me | любая аутентифицированная роль | 200 |
| PATCH /users/me | любая аутентифицированная роль | 200 |
| GET /users | owner, manager | 200 |
| GET /users/{id} | owner/manager: свой tenant; member/guest: только собственный профиль | 200 |
| POST /users | owner | 201 |
| GET /projects | любая аутентифицированная роль, только видимые проекты | 200 |
| POST /projects | owner, manager | 201 |
| GET /projects/{id} | любая роль, если проект видим | 200 |
| PATCH /projects/{id} | owner, manager, если проект видим | 200 |
| PUT /projects/{id} | owner, manager, если проект видим | 200 |
| DELETE /projects/{id} | owner, если проект видим | 204 |
| POST /projects/{id}/members | owner, manager, если проект видим; пользователь должен быть из того же tenant | 200 |
| GET /projects/{id}/tasks | любая роль, если проект видим | 200 |
| POST /projects/{id}/tasks | owner, manager, member, если проект видим | 201 |
| GET /tasks/{id} | любая роль, если проект задачи видим | 200 |
| PATCH /tasks/{id} | owner/manager; member только если автор или исполнитель; guest запрещён | 200 |
| GET /tasks/{id}/comments | любая роль, если проект задачи видим | 200 |
| POST /tasks/{id}/comments | owner, manager, member, если проект видим | 201 |
| GET /reports/project/{id} | те же права, что и для просмотра проекта | 200 |
| GET /admin/stats | owner, только данные своего tenant | 200 |

Для каждой операции: анонимный пользователь получает `401`; объект другого tenant или невидимый объект — `404`; видимый объект при недостаточной роли — `403`. Неизвестные поля JSON могут отклоняться с `400`.

