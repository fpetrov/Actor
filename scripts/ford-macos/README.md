# Публикация клиента для macOS

В Unity откройте **ACTOR → Ford → Build universal macOS release**. Настройки архитектуры редактора восстанавливаются после сборки. Для компиляции помощника обновления нужны Apple Command Line Tools. Для пакетного запуска используйте отдельную копию Unity-проекта со всеми локальными пакетами.

```sh
UNITY="/Applications/Unity/Hub/Editor/6000.6.4f1/Unity.app/Contents/MacOS/Unity"
"$UNITY" -batchmode -quit -projectPath "$PWD/Agents Arena" -buildTarget StandaloneOSX \
  -standaloneBuildSubtarget Player -executeMethod Actor.Presentation.FordFlat.Editor.FordMacRelease.Build \
  -fordFlatPlayer "$PWD/build/ford-flat/Bell at the Ford 2D.app" -logFile "$PWD/build/ford-flat-release.log"

python3 scripts/ford-macos/package-release.py \
  "build/ford-flat/Bell at the Ford 2D.app" "build/ford-site-release/bell-at-the-ford-macos.zip"
```

Упаковщик проверяет подпись, права запуска и архитектуры Intel и Apple Silicon, распаковывает ZIP и повторяет проверки. Задайте свободный путь для нового архива. Для публичного канала используйте полученные размер и SHA-256. Сборщик по умолчанию использует локальную подпись ad hoc. При наличии Developer ID подпишите и нотарифицируйте приложение до упаковки. [Публикация обновления](../../deploy/ford/website-release.md)
