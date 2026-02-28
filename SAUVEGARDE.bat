@echo off
chcp 65001 >nul
echo ════════════════════════════════════════════════════════════
echo  FL Recharge - Sauvegarde de la Base de Données
echo ════════════════════════════════════════════════════════════
echo.

REM Créer le dossier de sauvegarde s'il n'existe pas
if not exist "Sauvegardes" mkdir Sauvegardes

REM Générer le nom de fichier avec date et heure
for /f "tokens=2 delims==" %%I in ('wmic os get localdatetime /value') do set datetime=%%I
set datetime=%datetime:~0,8%_%datetime:~8,6%
set backup_file=Sauvegardes\database_backup_%datetime%.db

REM Copier la base de données
if exist database.db (
    copy database.db "%backup_file%" >nul
    echo ✓ Sauvegarde créée: %backup_file%
    echo.
    
    REM Afficher la taille
    for %%A in ("%backup_file%") do echo   Taille: %%~zA octets
    echo.
    
    REM Compter le nombre de sauvegardes
    for /f %%A in ('dir /b Sauvegardes\*.db 2^>nul ^| find /c /v ""') do set count=%%A
    echo   Total de sauvegardes: %count%
    echo.
    
    REM Avertir si trop de sauvegardes
    if %count% GTR 30 (
        echo ⚠ Vous avez plus de 30 sauvegardes.
        echo   Pensez à supprimer les anciennes sauvegardes du dossier "Sauvegardes"
        echo.
    )
) else (
    echo ❌ Fichier database.db introuvable
    echo.
)

echo ════════════════════════════════════════════════════════════
pause
