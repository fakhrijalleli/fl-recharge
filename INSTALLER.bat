@echo off
chcp 65001 >nul
echo ════════════════════════════════════════════════════════════
echo  FL Recharge - Installation
echo ════════════════════════════════════════════════════════════
echo.

REM Vérifier Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python n'est pas installé ou pas dans le PATH
    echo.
    echo Veuillez installer Python depuis https://www.python.org/downloads/
    echo IMPORTANT: Cochez "Add Python to PATH" pendant l'installation
    echo.
    pause
    exit /b 1
)

echo ✓ Python détecté
python --version
echo.

REM Créer environnement virtuel
echo [1/3] Création de l'environnement virtuel...
if exist venv (
    echo   → Environnement existant trouvé, suppression...
    rmdir /s /q venv
)
python -m venv venv
if errorlevel 1 (
    echo ❌ Erreur lors de la création de l'environnement virtuel
    pause
    exit /b 1
)
echo   ✓ Environnement virtuel créé
echo.

REM Activer et installer dépendances
echo [2/3] Installation des dépendances...
call venv\Scripts\activate.bat
pip install --upgrade pip >nul 2>&1
pip install -r requirements.txt
if errorlevel 1 (
    echo ❌ Erreur lors de l'installation des dépendances
    pause
    exit /b 1
)
echo   ✓ Dépendances installées
echo.

REM Initialiser la base de données
echo [3/3] Initialisation de la base de données...
if not exist database.db (
    python -c "from app import app, db; app.app_context().push(); db.create_all(); print('  ✓ Base de données créée')"
) else (
    echo   ✓ Base de données existante trouvée
)
echo.

echo ════════════════════════════════════════════════════════════
echo  ✓ Installation terminée avec succès !
echo ════════════════════════════════════════════════════════════
echo.
echo Pour démarrer l'application, double-cliquez sur DEMARRER.bat
echo.
pause
