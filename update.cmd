@echo off
rem Update Luna to the latest version from GitHub (Windows):   update.cmd
rem   1. copies config.json and portrait\nightstand.json to agent\backups\ first,
rem      so your settings are safe (both are yours and not in git)
rem   2. pulls the update, keeping any changes you made (git's autostash)
rem   3. installs any Python packages the update added, then checks her servers
rem update.sh does the same on Linux and macOS. Not tested on Windows yet.
setlocal
cd /d "%~dp0"

if not exist ".git" (
    echo This folder isn't a git clone, so there's nothing to pull. Clone it again with:
    echo   git clone https://github.com/fswolf/luna-local-agent.git
    goto :fail
)
where git >nul 2>nul || (echo git isn't installed - get it from https://git-scm.com & goto :fail)

for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "stamp=%%i"
set "backup=agent\backups\config-%stamp%.json"
set "standbackup=agent\backups\nightstand-%stamp%.json"
if exist config.json (
    if not exist agent\backups mkdir agent\backups
    copy /y config.json "%backup%" >nul && echo Saved your config.json as %backup%
)
if exist portrait\nightstand.json (
    if not exist agent\backups mkdir agent\backups
    copy /y portrait\nightstand.json "%standbackup%" >nul && echo Saved your portrait\nightstand.json as %standbackup%
)

git pull --autostash
if errorlevel 1 goto :clash
git diff --name-only --diff-filter=U | findstr . >nul
if not errorlevel 1 goto :clash
:pulled

rem config.json and portrait\nightstand.json used to be in git: the update that
rem took one out removes the old copy, so yours comes back from the backup above.
if not exist config.json if exist "%backup%" (
    copy /y "%backup%" config.json >nul && echo config.json: kept your settings ^(it's yours now, outside git^).
)
if not exist portrait\nightstand.json if exist "%standbackup%" (
    if not exist portrait mkdir portrait
    copy /y "%standbackup%" portrait\nightstand.json >nul && echo portrait\nightstand.json: kept your settings ^(it's yours now, outside git^).
)

echo.
if exist luna.cmd (
    call luna.cmd --update
) else (
    python launch.py --update
)
goto :end

:clash
rem Only your own files clashing, config.json and portrait/nightstand.json (yours
rem against the update's, or the update taking one out of git): keep yours from
rem the backup and carry on. Anything else clashing, or nothing (the pull failed
rem for another reason): stop and say so.
git diff --name-only --diff-filter=U > "%TEMP%\luna-update.txt"
findstr . "%TEMP%\luna-update.txt" >nul || goto :realclash
findstr /v /x /c:"config.json" /c:"portrait/nightstand.json" "%TEMP%\luna-update.txt" >nul && goto :realclash
findstr /x /c:"config.json" "%TEMP%\luna-update.txt" >nul && if not exist "%backup%" goto :realclash
findstr /x /c:"portrait/nightstand.json" "%TEMP%\luna-update.txt" >nul && if not exist "%standbackup%" goto :realclash
findstr /x /c:"config.json" "%TEMP%\luna-update.txt" >nul || goto :clashstand
git checkout -q HEAD -- config.json 2>nul || git rm -q --cached config.json >nul 2>nul
copy /y "%backup%" config.json >nul
echo config.json: kept your settings.
:clashstand
findstr /x /c:"portrait/nightstand.json" "%TEMP%\luna-update.txt" >nul || goto :clashdone
git checkout -q HEAD -- portrait/nightstand.json 2>nul || git rm -q --cached portrait/nightstand.json >nul 2>nul
copy /y "%standbackup%" portrait\nightstand.json >nul
echo portrait\nightstand.json: kept your settings.
:clashdone
git reset -q
git stash drop -q 2>nul
goto :pulled

:realclash
echo.
echo The update didn't go through cleanly - you and the update changed the same file.
echo 'git status' shows which. To take the update's version of one:  git checkout HEAD -- ^<file^>
if exist "%backup%" echo Your config.json is safe in %backup% - copy it back over config.json to keep your settings.
if exist "%standbackup%" echo Your portrait\nightstand.json is safe in %standbackup% - copy it back over portrait\nightstand.json to keep it.
:fail
pause
exit /b 1

:end
endlocal
