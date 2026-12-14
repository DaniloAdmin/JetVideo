# Подключить тестовый аккаунт TikTok

Предпросмотр ролика можно попробовать без регистрации приложения. Для реальной отправки из JetVideo нужен отдельный проект в TikTok for Developers, доступ к Content Posting API и работающий сервер авторизации. Существующий `.env` содержит настройки Buffer и R2. Для TikTok используются собственные данные.

1. Создайте Desktop приложение в TikTok for Developers. В Sandbox добавьте **Login Kit** и **Content Posting API → Direct Post** с разрешением `video.publish`. Добавьте свой тестовый аккаунт в список Target users. TikTok может попросить подтвердить адреса проекта. В тестовой среде публичные ролики недоступны.
2. В настройках Login Kit добавьте callback `http://127.0.0.1:8765/tiktok/callback`. Он должен точно совпадать с адресом в JetVideo и на сервере авторизации.
3. В отдельном окне PowerShell установите переменные для серверного процесса. `TIKTOK_CLIENT_KEY` и `TIKTOK_CLIENT_SECRET` берутся из настроек этого окружения TikTok. Для `JETVIDEO_TIKTOK_BACKEND_ACCESS_KEY` создайте отдельный случайный ключ из 32 или более букв, цифр, `-` и `_`. Он нужен и серверу, и тестовому JetVideo.

   ```powershell
   $env:TIKTOK_CLIENT_KEY = Read-Host 'TikTok Client key'
   $env:TIKTOK_CLIENT_SECRET = [System.Net.NetworkCredential]::new('', (Read-Host 'TikTok Client secret' -AsSecureString)).Password
   $env:JETVIDEO_TIKTOK_BACKEND_ACCESS_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'JetVideo authorization server access key' -AsSecureString)).Password
   python tiktok_auth_server.py
   ```

   Запускайте команду из каталога с `tiktok_auth_server.py` и `tiktok_auth.py`. Нужен Python 3.10 или новее. В окне появится адрес `http://127.0.0.1:8766`.
4. Скопируйте `tiktok-preview.example.json` в папку `JetVideo Data` рядом с `JetVideo.exe` и назовите копию `tiktok-preview.json`. Заполните `client_key` и `backend_access_key`. Оставьте адрес `http://127.0.0.1:8766`, если запускаете сервер на своём компьютере.
5. Нажмите «Опубликовать в TikTok» → «Подключить напрямую» и подтвердите вход в браузере. В поле «Аккаунт TikTok» выберите нужный аккаунт с пометкой «Напрямую», затем выберите тестовый ролик и подтвердите отправку.

При первом чтении настроек JetVideo в Windows шифрует `backend_access_key` для текущей учётной записи. При переносе на другой ПК или в другой профиль Windows заполните исходный ключ в новой копии примера.

При локальном тесте сервер доступен только на том же компьютере. Для доступа с другого компьютера разместите его за HTTPS прокси с ограничением запросов. Тестовый сервер хранит токены в памяти, поэтому после его перезапуска нужно повторить подключение. Секрет TikTok вводится только для серверного процесса. Для публичного выпуска потребуется одобрение интеграции и аудит TikTok.

[Настройка Sandbox](https://developers.tiktok.com/docs/en/add-a-sandbox) · [Login Kit для Desktop](https://developers.tiktok.com/docs/en/login-kit-desktop) · [Direct Post](https://developers.tiktok.com/docs/en/content-posting-api-get-started)
