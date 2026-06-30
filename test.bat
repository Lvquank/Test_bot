@echo off
set PYTHON=C:\Users\ADMIN\AppData\Local\Python\pythoncore-3.14-64\python.exe
set DIR=%~dp0

echo.
echo ========================================
echo  OptiBot Test Menu
echo ========================================
echo  1. Hoi mot cau (YouTube)
echo  2. Hoi mot cau (Schedule)
echo  3. Hoi mot cau tu nhap
echo  4. Chat tuong tac (REPL)
echo  5. Chay scraper (--dry-run, 5 bai)
echo  6. Thoat
echo ========================================
set /p choice="Chon (1-6): "

if "%choice%"=="1" (
    echo.
    %PYTHON% "%DIR%gemini_chat.py" "How do I add a YouTube video?"
    pause
    goto :eof
)

if "%choice%"=="2" (
    echo.
    %PYTHON% "%DIR%gemini_chat.py" "How do I set up a schedule for my screens?"
    pause
    goto :eof
)

if "%choice%"=="3" (
    echo.
    set /p q="Nhap cau hoi: "
    %PYTHON% "%DIR%gemini_chat.py" %q%
    pause
    goto :eof
)

if "%choice%"=="4" (
    echo.
    echo (Go 'quit' de thoat)
    %PYTHON% "%DIR%gemini_chat.py"
    goto :eof
)

if "%choice%"=="5" (
    echo.
    %PYTHON% "%DIR%main.py" --dry-run --limit 5
    pause
    goto :eof
)

echo Thoat.
