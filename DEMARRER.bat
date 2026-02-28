@echo off
chcp 65001 >nul
echo ════════════════════════════════════════════════════════════
echo  FL Recharge - Démarrage
echo ════════════════════════════════════════════════════════════
echo.

REM Vérifier que l'environnement virtuel existe
if not exist venv (
    echo ❌ Environnement virtuel non trouvé
    echo.
    echo Veuillez d'abord exécuter INSTALLER.bat
    echo.
    pause
    exit /b 1
)

REM Activer l'environnement virtuel
call venv\Scripts\activate.bat

REM Démarrer l'application
echo ✓ Démarrage de l'application...
echo.
echo ════════════════════════════════════════════════════════════
echo  Application démarrée !
echo ════════════════════════════════════════════════════════════
echo.
echo  → Ouvrez votre navigateur et allez sur:
echo     http://127.0.0.1:5000
echo.
echo  → Identifiants par défaut:
echo     Utilisateur: admin
echo     Mot de passe: admin123
echo.
echo  → Pour arrêter: Fermez cette fenêtre ou appuyez sur Ctrl+C
echo.
echo ════════════════════════════════════════════════════════════
echo.

REM Ouvrir automatiquement le navigateur
start http://127.0.0.1:5000

REM Lancer Flask
python app.py

pause
