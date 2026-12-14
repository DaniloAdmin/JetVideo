# JetVideo 1.2.0 · v1.2.0

Все три варианта используют один JetVideo.exe. Собирайте из чистого исходного архива на Windows x64. Для этого выпуска использованы CPython 3.12.14, Tk 8.6, PyInstaller 6.22.3 и Inno Setup 6.7.1.

1. Подготовьте каталог tools рядом с каталогом исходников. Скопируйте FFmpeg, FFprobe и папку whisper из полной сборки либо соберите их по инструкциям в архивах исходников. Проверьте BINARY_SHA256.json и файлы PROVENANCE. Добавьте tools в PATH для тестов.
2. Запустите build_windows.bat. Для отдельной проверки используйте python -m pytest -q и python release_security.py. Убедитесь, что обязательные проверки не пропущены.
3. Для установки поместите в tools/qwen файлы лицензий и сведения о происхождении Qwen3.5-2B, а в tools/qwen/runtime файлы CPU из [llama.cpp b12774](https://github.com/ggml-org/llama.cpp/releases/tag/b12774), включая лицензии. Список имён, адреса загрузки и SHA-256 дополнительных компонентов указаны в installer.iss. Запустите build_installer.bat. Ключ /DToolsDir позволяет указать другой каталог.
4. Запустите package_release.py с аргументами --ffmpeg-directory, --ffmpeg-source, --whisper-directory и --dependency-sources. Полученный ZIP содержит Base. Для полного варианта в распакованную чистую копию добавьте только ggml-small.bin, ggml-large-v3.bin и их PROVENANCE из tools/whisper. Упакуйте содержимое в JetVideo-1.2.0-Windows-x64-Full.7z с томами по 1900 МиБ.
5. Добавьте JetVideo-Setup.exe и оба тома к архивам в release/v1.2.0. Пересчитайте SHA256SUMS.txt для всех файлов. Сверьте имена с [описанием выпуска](RELEASE_NOTES.md). Проверьте распакованную программу из другого рабочего каталога командой JetVideo.exe --portable-test с абсолютным путём к новому файлу отчёта JSON. Оставьте в PATH только системные папки Windows.
6. В репозиторий переносите содержимое архива исходников приложения. Установщик, переносимые сборки, исходные архивы и контрольные суммы прикладываются к выпуску отдельно. Не переносите рабочую папку пользователя.
