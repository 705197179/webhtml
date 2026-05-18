@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt
if "%~1"=="" (
  echo Usage: test.bat "WECHAT_ARTICLE_URL"
  exit /b 1
)
python .\bin\wechat_to_obsidian.py "%~1" --dry-run
