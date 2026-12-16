# lab1-site-opt

Готовая оптимизированная версия

## Запуск

```bash
go run .
```

Открыть: http://localhost:3000

## Что сделано

- JPEG → WebP, варианты размеров для hero и карточек.
- Hero переведён с CSS background на `<picture>/<img>` с `fetchpriority="high"`.
- Для карточек добавлены `width`, `height`, `alt`, `loading="lazy"`, `decoding="async"`.
- Убран CSS `@import` и удалён большой неиспользуемый CSS/utility-код.
- Удалён неиспользуемый `vendor-bundle.js`.
- `app.js` — `defer`, аналитика — `async`.
- Убраны тяжёлая инициализация и 250-мс busy-loop.
- Для рекламного блока зарезервировано место, чтобы не было Layout Shift.
- В Go-сервер добавлены gzip, `Vary: Accept-Encoding` и правильные Cache-Control.
- HTML: `no-cache`; остальная статика: `public, max-age=31536000, immutable`.
