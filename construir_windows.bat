@echo off
chcp 65001 >nul
echo Gerando o videoia.exe (precisa de Python 3.10+; o FFmpeg e baixado sozinho se faltar)...
python construir_executavel.py
if errorlevel 1 (echo. & echo Falhou. Veja a mensagem acima. & pause & exit /b 1)
echo.
echo Pronto: dist\videoia\videoia.exe  (de dois cliques para abrir o editor)
pause
