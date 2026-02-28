@echo off
echo ============================================
echo  Recharge TN - Build EXE avec PyInstaller
echo ============================================
echo.

echo [1/2] Installation de PyInstaller...
pip install pyinstaller

echo.
echo [2/2] Compilation en cours...
pyinstaller --onefile --name "RechargeTN" ^
  --add-data "templates;templates" ^
  --add-data "static;static" ^
  app.py

echo.
echo ============================================
echo  Build termine !
echo  Executable : dist\RechargeTN.exe
echo ============================================
pause
