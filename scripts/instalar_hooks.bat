@echo off
REM Activa los hooks de git versionados en scripts/hooks.
REM Doble clic y listo. Hay que correrlo una sola vez por clon del repo.
cd /d "%~dp0.."
git config core.hooksPath scripts/hooks
echo.
echo Hooks activados: antes de cada commit se corren los tests.
echo Para desactivar:  git config --unset core.hooksPath
echo.
pause
