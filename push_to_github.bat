@echo off
title Push LibroIA to GitHub
echo ======================================================================
echo  Uploading LibroIA to GitHub
echo  Repository: https://github.com/Goanarchy/LibroIA
echo ======================================================================
echo.
echo Connecting to GitHub and pushing main branch...
echo.
git push -u origin main
echo.
if %ERRORLEVEL% EQU 0 (
    echo ======================================================================
    echo  SUCCESS! Repository successfully pushed to GitHub:
    echo  https://github.com/Goanarchy/LibroIA
    echo ======================================================================
) else (
    echo ======================================================================
    echo  If prompted, use your GitHub username (Goanarchy) and Personal Access
    echo  Token (PAT) as password, or authorize via your browser.
    echo ======================================================================
)
pause
