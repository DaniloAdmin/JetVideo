# JetVideo Next

[English](README.md) · [Українська](README.uk.md) · [Русский](README.ru.md)

Монтуй серії у вертикальне відео, створюй субтитри на комп’ютері й плануй публікації в TikTok через Buffer та Cloudflare R2.

**[Завантажити Setup · Windows x64](https://github.com/DaniloAdmin/JetVideo/releases/download/v2.0.0/JetVideo-Setup.exe)** · [Портативний ZIP](https://github.com/DaniloAdmin/JetVideo/releases/download/v2.0.0/JetVideo-Next-2.0.0-Windows-x64.zip) · [SHA-256](https://github.com/DaniloAdmin/JetVideo/releases/download/v2.0.0/SHA256SUMS.txt)

## Що нового у 2.0.0

- Новий інтерфейс із трьома розділами. Локальна довідка з пошуком замінила чат Qwen.
- Автомонтаж із вибором порядку серій, пошуком заставок, переглядом стиків, ручним коригуванням, збереженням проєкту та сповіщеннями Windows.
- Вертикальний редактор із пресетами, фоном, зацикленим відео, музикою і автоматичною зміною номера серії. Проба на 10 секунд, експорт 1080 × 1920, 60 кадрів/с.
- Субтитри Whisper, оформлення тексту, імпорт та експорт SRT, нарізка до вибраної папки.
- Вибір каналу Buffer, погодження публікацій, розклад, історія та окремий код випуску для повторної нумерації.

## Встановлення

Для Windows 10 або 11 x64 з WebView2 Runtime. **Інтерфейс програми російською.** Вибери папку з правом запису. Обидві збірки містять Whisper Base, Silero та FFmpeg. Портативний ZIP розпакуй повністю й відкрий JetVideo Next.exe.

Setup дозволяє окремо завантажити Whisper Large v3 (3,1 ГБ) для розпізнавання мовлення, CUDA (736 МБ) для його прискорення і NVENC (119 МБ) для кодування відео та експорту із субтитрами. Завантаження перевіряються за SHA-256. Для прискорення потрібна сумісна відеокарта NVIDIA та драйвер. Базова версія працює на процесорі.

Встанови Next окремо від 1.2.0. Налаштування й профілі з JetVideo Data автоматично не переносяться. Налаштуй підключення заново. Не запускай WATCH у двох версіях для одного каналу.

[1.2.0](https://github.com/DaniloAdmin/JetVideo/releases/tag/v1.2.0) · [Changelog](CHANGELOG.md) · [Build](BUILD.md) · [GPLv3](LICENSE) · [Third-party components](THIRD_PARTY_NOTICES.md)
