@echo off
rem Windows: drag PDFs or a folder onto this file. The first run also installs what is needed.
setlocal
set "HERE=%~dp0"
set "APP=%HERE%.venv\Scripts\rpg2epub.exe"
set "RESULT=1"

if "%~1"=="" goto nothing
rem Also set up again if the folder was moved, which breaks the installed copy.
if not exist "%APP%" goto findpython
"%APP%" --help >nul 2>&1
if not errorlevel 1 goto convert

:findpython

set "PY=py -3"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 goto setup
set "PY=python"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 goto setup
echo Python 3.11 or newer is needed.
echo Get it from https://www.python.org/downloads/ and then drag your PDF here again.
goto end

:setup
echo Setting up. This happens once and takes a minute or two...
%PY% -m venv --clear "%HERE%.venv"
if errorlevel 1 goto failed
"%HERE%.venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -e "%HERE%."
if errorlevel 1 goto failed

:convert
"%APP%" -o "%HERE%epubs" %*
set "RESULT=%ERRORLEVEL%"
if not defined CI if exist "%HERE%epubs" start "" "%HERE%epubs"
goto end

:nothing
echo Nothing to convert. Drag a PDF, or a folder of PDFs, onto convert.bat.
goto end

:failed
echo Setup failed. Check that you are connected to the internet and try again.

:end
echo.
pause
exit /b %RESULT%
