# 📱 Recharge TN — Gestion Cartes de Recharge Téléphonique

Application web locale pour gérer un commerce de cartes de recharge (Orange, Ooredoo, Tunisie Telecom).

---

## 📁 Structure du projet

```
PythonProject1/
├── app.py              # Application Flask principale (routes)
├── models.py           # Modèles SQLAlchemy (tables SQLite)
├── database.db         # Base de données SQLite (créée automatiquement)
├── requirements.txt    # Dépendances Python
├── README.md           # Ce fichier
├── templates/
│   ├── base.html       # Layout commun (navbar, flash messages)
│   ├── login.html      # Page de connexion
│   ├── dashboard.html  # Tableau de bord
│   ├── produits.html   # Liste des produits
│   ├── produit_form.html  # Formulaire ajout/modification produit
│   ├── ventes.html     # Historique des ventes
│   ├── vente_form.html # Formulaire nouvelle vente
│   ├── vente_detail.html  # Détail d'une vente
│   ├── achats.html     # Historique des achats
│   └── achat_form.html # Formulaire nouvel achat
└── static/
    └── style.css       # Styles personnalisés
```

---

## 🗄️ Structure SQL des tables

```sql
-- Produits (cartes de recharge)
CREATE TABLE produit (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    operateur   TEXT NOT NULL,       -- 'Orange', 'Ooredoo', 'Tunisie Telecom'
    valeur      REAL NOT NULL,       -- Valeur nominale (5, 10, 20...)
    prix_achat  REAL NOT NULL,       -- Prix d'achat unitaire
    prix_vente  REAL NOT NULL,       -- Prix de vente unitaire
    stock       INTEGER NOT NULL DEFAULT 0
);

-- Ventes (transactions)
CREATE TABLE vente (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    date_vente  DATETIME NOT NULL,
    total_ttc   REAL NOT NULL DEFAULT 0.0,
    total_marge REAL NOT NULL DEFAULT 0.0
);

-- Lignes de vente (détail produits par vente)
CREATE TABLE ligne_vente (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    vente_id            INTEGER NOT NULL REFERENCES vente(id),
    produit_id          INTEGER NOT NULL REFERENCES produit(id),
    quantite            INTEGER NOT NULL,
    prix_vente_unitaire REAL NOT NULL,
    prix_achat_unitaire REAL NOT NULL,
    total_ligne         REAL NOT NULL,
    marge_ligne         REAL NOT NULL
);

-- Achats (entrées de stock)
CREATE TABLE achat (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    produit_id          INTEGER NOT NULL REFERENCES produit(id),
    date_achat          DATETIME NOT NULL,
    quantite            INTEGER NOT NULL,
    prix_achat_unitaire REAL NOT NULL,
    total_achat         REAL NOT NULL,
    note                TEXT
);
```

---

## ⚙️ Installation

### Prérequis
- Python 3.9 ou supérieur

### 1. Créer un environnement virtuel

```bash
python -m venv venv
```

### 2. Activer l'environnement virtuel

**Windows (PowerShell) :**
```powershell
venv\Scripts\Activate.ps1
```

**Windows (CMD) :**
```cmd
venv\Scripts\activate.bat
```

### 3. Installer les dépendances

```bash
pip install -r requirements.txt
```

---

## 🚀 Lancer l'application

```bash
python app.py
```

Puis ouvrir le navigateur sur : **http://127.0.0.1:5000**

### Identifiants par défaut
| Champ       | Valeur     |
|-------------|------------|
| Utilisateur | `admin`    |
| Mot de passe| `admin123` |

> Pour changer les identifiants : modifier `ADMIN_USER` et `ADMIN_PASS` dans `app.py` (lignes ~25-26).

---

## 📦 Transformer en .exe avec PyInstaller

### 1. Installer PyInstaller

```bash
pip install pyinstaller
```

### 2. Générer l'exécutable

```bash
pyinstaller --onefile --windowed --name "RechargeTN" ^
  --add-data "templates;templates" ^
  --add-data "static;static" ^
  app.py
```

> **Note Windows** : utiliser `;` comme séparateur dans `--add-data`.

### 3. Résultat

L'exécutable sera dans le dossier `dist/RechargeTN.exe`.

Double-cliquer sur `RechargeTN.exe` pour lancer l'application,  
puis ouvrir **http://127.0.0.1:5000** dans le navigateur.

### 4. Script PyInstaller complet (recommandé)

Créer un fichier `build.bat` dans le projet :

```bat
@echo off
pip install pyinstaller
pyinstaller --onefile --name "RechargeTN" ^
  --add-data "templates;templates" ^
  --add-data "static;static" ^
  app.py
echo.
echo Build terminé ! Exécutable dans dist\RechargeTN.exe
pause
```

---

## 🔧 Fonctionnalités

| Fonctionnalité         | Description |
|------------------------|-------------|
| **Dashboard**          | CA du jour, bénéfice, alertes stock faible |
| **Gestion produits**   | CRUD complet, filtre par opérateur |
| **Nouvelle vente**     | Multi-lignes, calcul auto total + marge, déduction stock |
| **Historique ventes**  | Détail, annulation avec restauration stock |
| **Achats / Stock**     | Entrée de stock avec historique |
| **Export CSV**         | Export complet des ventes (séparateur `;`) |
| **Login admin**        | Session simple sécurisée |

---

## 🌐 Déploiement

### Option 1: Installation PC Client (Recommandée)

**Installation automatique:**
1. Double-cliquer sur `INSTALLER.bat`
2. Attendre la fin de l'installation
3. Double-cliquer sur `DEMARRER.bat`
4. L'application s'ouvre automatiquement dans le navigateur

**Sauvegarde quotidienne:**
- Double-cliquer sur `SAUVEGARDE.bat` pour créer une copie de la base de données

**Voir `INSTALL.md` pour le guide complet**

### Option 2: Déploiement en Ligne

**PythonAnywhere (Gratuit):**
1. Créer compte sur https://www.pythonanywhere.com
2. Uploader les fichiers via Git ou interface web
3. Configurer Web App (Flask)
4. Installer dépendances: `pip install --user -r requirements.txt`

**Render (Gratuit):**
1. Push le code sur GitHub
2. Connecter le repo sur https://render.com
3. Render détecte automatiquement `render.yaml`
4. Déploiement automatique

**Voir `INSTALL.md` pour les instructions détaillées**

---

## 📝 Notes

- La base de données `database.db` est créée automatiquement au premier lancement.
- L'application fonctionne **100% hors ligne** (offline).
- Bootstrap 5 et Bootstrap Icons sont chargés via CDN. Pour un usage 100% offline,
  télécharger les fichiers CSS/JS et les placer dans `static/`.
- **Sécurité**: Le mot de passe admin est hashé avec Werkzeug (bcrypt)
- **Session**: Timeout automatique après 30 minutes d'inactivité
