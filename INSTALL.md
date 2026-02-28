# FL Recharge - Guide d'Installation

## Prérequis
- Windows 10/11
- Python 3.10 ou supérieur

## Installation Automatique (Recommandée)

### 1. Télécharger Python
- Aller sur https://www.python.org/downloads/
- Télécharger Python 3.11 ou plus récent
- **IMPORTANT**: Cocher "Add Python to PATH" pendant l'installation

### 2. Installer l'application
1. Extraire le dossier `FL_Recharge` sur le bureau
2. Double-cliquer sur `INSTALLER.bat`
3. Attendre la fin de l'installation (1-2 minutes)

### 3. Lancer l'application
- Double-cliquer sur `DEMARRER.bat`
- L'application s'ouvre dans votre navigateur à http://127.0.0.1:5000
- **Identifiants par défaut**: 
  - Utilisateur: `admin`
  - Mot de passe: `admin123`

### 4. Arrêter l'application
- Fermer la fenêtre noire (terminal)
- OU appuyer sur `Ctrl+C` dans le terminal

---

## Installation Manuelle

### 1. Ouvrir PowerShell
- Clic droit sur le dossier → "Ouvrir dans le terminal"

### 2. Créer environnement virtuel
```powershell
python -m venv venv
```

### 3. Activer l'environnement
```powershell
.\venv\Scripts\Activate.ps1
```

Si erreur "scripts désactivés":
```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### 4. Installer les dépendances
```powershell
pip install -r requirements.txt
```

### 5. Lancer l'application
```powershell
python app.py
```

---

## Utilisation Quotidienne

1. **Démarrer**: Double-clic sur `DEMARRER.bat`
2. **Navigateur**: Aller sur http://127.0.0.1:5000
3. **Connexion**: admin / admin123
4. **Arrêter**: Fermer le terminal

---

## Sauvegarde des Données

La base de données est dans le fichier `database.db`

**Pour sauvegarder**:
- Copier `database.db` vers un dossier sécurisé
- Recommandé: Sauvegarde quotidienne automatique

**Pour restaurer**:
- Remplacer `database.db` par votre sauvegarde

---

## Changer le Mot de Passe Admin

Éditer `app.py` ligne 36:
```python
ADMIN_PASS_HASH = generate_password_hash('VOTRE_NOUVEAU_MOT_DE_PASSE')
```

---

## Accès Réseau Local (Optionnel)

Pour accéder depuis d'autres PC du même réseau:

1. Éditer `app.py` ligne 1757:
```python
app.run(debug=False, host='0.0.0.0', port=5000)
```

2. Trouver votre IP locale:
```powershell
ipconfig
```

3. Sur les autres PC: http://VOTRE_IP:5000

---

## Dépannage

### "Python n'est pas reconnu"
→ Réinstaller Python en cochant "Add to PATH"

### "Impossible de charger le fichier... scripts désactivés"
→ Exécuter dans PowerShell (admin):
```powershell
Set-ExecutionPolicy RemoteSigned
```

### Port 5000 déjà utilisé
→ Changer le port dans `app.py` ligne 1757:
```python
app.run(debug=False, host='127.0.0.1', port=8080)
```

### Base de données corrompue
→ Supprimer `database.db` (l'app en recréera une vide)

---

## Support
Contact: votre_email@example.com
