"""
app.py - Application principale Flask
Gestion des cartes de recharge téléphonique (Orange, Ooredoo, Tunisie Telecom)
"""

import os
import csv
import io
from datetime import datetime, date, timedelta
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from collections import defaultdict
from flask import Flask, render_template, request, redirect, url_for, flash, session, Response, jsonify
from sqlalchemy import text, extract
from sqlalchemy.orm import joinedload
from models import (db, Produit, Vente, LigneVente, Achat,
                    Client, Fournisseur, PrixClientProduit,
                    PrixFournisseurProduit, PaiementVente, PaiementAchat,
                    PaiementDetteClient, PaiementDetteFournisseur,
                    Bilan, LigneBilan, ConfigInitiale)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

app = Flask(__name__)
app.secret_key = 'recharge_tn_secret_2024'  # Clé secrète pour les sessions Flask

# Chemin de la base de données SQLite (même dossier que app.py)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = f"sqlite:///{os.path.join(BASE_DIR, 'database.db')}"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Identifiants admin (mot de passe hashé pour la sécurité)
ADMIN_USER = 'admin'
ADMIN_PASS_HASH = generate_password_hash('admin123')

# Session timeout (30 minutes)
app.permanent_session_lifetime = timedelta(minutes=30)

db.init_app(app)

# Création automatique des tables au démarrage
# + mini-migration SQLite (ajout de colonnes manquantes sur une DB existante)
def _sqlite_columns(table_name: str) -> set:
    cols = set()
    res = db.session.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    for r in res:
        # PRAGMA table_info: cid, name, type, notnull, dflt_value, pk
        cols.add(r[1])
    return cols


def _sqlite_add_column_if_missing(table_name: str, column_name: str, ddl_fragment: str) -> None:
    existing = _sqlite_columns(table_name)
    if column_name in existing:
        return
    db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {ddl_fragment}"))


with app.app_context():
    db.create_all()

    # Migration incrémentale (SQLite) : colonnes ajoutées par les nouvelles fonctionnalités
    try:
        # Vente: client + paiement
        _sqlite_add_column_if_missing('vente', 'client_id', 'INTEGER')
        _sqlite_add_column_if_missing('vente', 'montant_paye', 'FLOAT NOT NULL DEFAULT 0.0')
        _sqlite_add_column_if_missing('vente', 'statut_paiement', "VARCHAR(20) NOT NULL DEFAULT 'complet'")

        # Achat: fournisseur + paiement
        _sqlite_add_column_if_missing('achat', 'fournisseur_id', 'INTEGER')
        _sqlite_add_column_if_missing('achat', 'montant_paye', 'FLOAT NOT NULL DEFAULT 0.0')
        _sqlite_add_column_if_missing('achat', 'statut_paiement', "VARCHAR(20) NOT NULL DEFAULT 'complet'")

        # Client: dette antérieure
        _sqlite_add_column_if_missing('client', 'dette_anterieure', 'FLOAT NOT NULL DEFAULT 0.0')

        # Fournisseur: dette antérieure
        _sqlite_add_column_if_missing('fournisseur', 'dette_anterieure', 'FLOAT NOT NULL DEFAULT 0.0')

        # Mode de paiement
        _sqlite_add_column_if_missing('vente', 'mode_paiement', "VARCHAR(20) NOT NULL DEFAULT 'espece'")
        _sqlite_add_column_if_missing('achat', 'mode_paiement', "VARCHAR(20) NOT NULL DEFAULT 'espece'")
        _sqlite_add_column_if_missing('paiement_vente', 'mode_paiement', "VARCHAR(20) NOT NULL DEFAULT 'espece'")
        _sqlite_add_column_if_missing('paiement_achat', 'mode_paiement', "VARCHAR(20) NOT NULL DEFAULT 'espece'")
        _sqlite_add_column_if_missing('paiement_dette_client', 'mode_paiement', "VARCHAR(20) NOT NULL DEFAULT 'espece'")
        _sqlite_add_column_if_missing('paiement_dette_fournisseur', 'mode_paiement', "VARCHAR(20) NOT NULL DEFAULT 'espece'")

        db.session.commit()
    except Exception:
        db.session.rollback()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def login_required(f):
    """Décorateur pour protéger les routes nécessitant une connexion."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('logged_in'):
            flash('Veuillez vous connecter.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


@app.before_request
def refresh_session():
    """Rafraîchir la durée de session à chaque requête (sliding expiration)."""
    session.modified = True


def _sum_by_mode(paiements, mode):
    """Somme des montants d'une liste de paiements filtrés par mode."""
    return round(sum(p.montant for p in paiements if p.mode_paiement == mode), 3)


def get_cash_balances():
    """Calcule les soldes de trésorerie cumulés (espece, cheque, banque).
    Retourne un dict avec toutes les clés utiles."""
    config = ConfigInitiale.query.first()
    solde_espece_init = config.solde_espece_initial if config else 0.0
    solde_cheque_init = config.solde_cheque_initial if config else 0.0
    solde_banque_init = config.solde_banque_initial if config else 0.0

    all_pv = PaiementVente.query.all()
    all_pdc = PaiementDetteClient.query.all()
    all_pa = PaiementAchat.query.all()
    all_pdf = PaiementDetteFournisseur.query.all()

    entrees_espece = round(solde_espece_init + _sum_by_mode(all_pv, 'espece') + _sum_by_mode(all_pdc, 'espece'), 3)
    entrees_cheque = round(solde_cheque_init + _sum_by_mode(all_pv, 'cheque') + _sum_by_mode(all_pdc, 'cheque'), 3)
    entrees_virement = round(solde_banque_init + _sum_by_mode(all_pv, 'virement') + _sum_by_mode(all_pdc, 'virement'), 3)

    sorties_espece = round(_sum_by_mode(all_pa, 'espece') + _sum_by_mode(all_pdf, 'espece'), 3)
    sorties_cheque = round(_sum_by_mode(all_pa, 'cheque') + _sum_by_mode(all_pdf, 'cheque'), 3)
    sorties_virement = round(_sum_by_mode(all_pa, 'virement') + _sum_by_mode(all_pdf, 'virement'), 3)

    total_pris_en_poche = round(sum(b.pris_en_poche for b in Bilan.query.all()), 3)

    solde_espece = round(entrees_espece - sorties_espece - total_pris_en_poche, 3)
    solde_cheque = round(entrees_cheque - sorties_cheque, 3)
    solde_virement = round(entrees_virement - sorties_virement, 3)
    solde_global = round(solde_espece + solde_cheque + solde_virement, 3)

    return {
        'config': config,
        'solde_espece_init': solde_espece_init,
        'solde_cheque_init': solde_cheque_init,
        'solde_banque_init': solde_banque_init,
        'all_pv': all_pv, 'all_pdc': all_pdc, 'all_pa': all_pa, 'all_pdf': all_pdf,
        'entrees_espece': entrees_espece, 'entrees_cheque': entrees_cheque, 'entrees_virement': entrees_virement,
        'sorties_espece': sorties_espece, 'sorties_cheque': sorties_cheque, 'sorties_virement': sorties_virement,
        'total_pris_en_poche': total_pris_en_poche,
        'solde_espece': solde_espece, 'solde_cheque': solde_cheque,
        'solde_virement': solde_virement, 'solde_global': solde_global,
    }


def calculate_pump(produit_id):
    """Calcule le Prix Unitaire Moyen Pondéré d'un produit à partir des achats."""
    achats = Achat.query.filter_by(produit_id=produit_id).all()
    if achats:
        total_qte = sum(a.quantite for a in achats)
        total_val = sum(a.quantite * a.prix_achat_unitaire for a in achats)
        return round(total_val / total_qte, 3) if total_qte > 0 else Produit.query.get(produit_id).prix_achat
    produit = Produit.query.get(produit_id)
    return produit.prix_achat if produit else 0.0


def update_payment_status(entity, total_field='total_ttc'):
    """Met à jour le statut de paiement d'une vente ou d'un achat."""
    total = getattr(entity, total_field)
    if entity.montant_paye >= round(total, 3):
        entity.statut_paiement = 'complet'
    elif entity.montant_paye > 0:
        entity.statut_paiement = 'partiel'
    else:
        entity.statut_paiement = 'impaye'


# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Page de connexion admin."""
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        if username == ADMIN_USER and check_password_hash(ADMIN_PASS_HASH, password):
            session.permanent = True
            session['logged_in'] = True
            flash('Connexion réussie.', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Identifiants incorrects.', 'danger')
    return render_template('login.html')


@app.route('/logout')
def logout():
    """Déconnexion et redirection vers login."""
    session.clear()
    flash('Déconnecté avec succès.', 'info')
    return redirect(url_for('login'))


# ---------------------------------------------------------------------------
# Configuration initiale
# ---------------------------------------------------------------------------

@app.route('/config-initiale', methods=['GET', 'POST'])
@login_required
def config_initiale():
    """Configuration initiale : soldes de départ, dettes existantes, investissements."""
    config = ConfigInitiale.query.first()
    
    if request.method == 'POST':
        date_config = request.form.get('date_config', date.today().isoformat())
        solde_espece = float(request.form.get('solde_espece', 0) or 0)
        solde_cheque = float(request.form.get('solde_cheque', 0) or 0)
        solde_banque = float(request.form.get('solde_banque', 0) or 0)
        investissement = float(request.form.get('investissement', 0) or 0)
        notes = request.form.get('notes', '').strip()
        
        if config:
            # Mise à jour
            config.date_config = date.fromisoformat(date_config)
            config.solde_espece_initial = round(solde_espece, 3)
            config.solde_cheque_initial = round(solde_cheque, 3)
            config.solde_banque_initial = round(solde_banque, 3)
            config.investissement_initial = round(investissement, 3)
            config.notes = notes
            flash('Configuration initiale mise à jour.', 'success')
        else:
            # Création
            config = ConfigInitiale(
                date_config=date.fromisoformat(date_config),
                solde_espece_initial=round(solde_espece, 3),
                solde_cheque_initial=round(solde_cheque, 3),
                solde_banque_initial=round(solde_banque, 3),
                investissement_initial=round(investissement, 3),
                notes=notes
            )
            db.session.add(config)
            flash('Configuration initiale créée avec succès.', 'success')
        
        db.session.commit()
        return redirect(url_for('config_initiale'))
    
    return render_template('config_initiale.html', config=config, aujourd_hui=date.today())


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@app.route('/')
@login_required
def dashboard():
    """Page principale — Centre de commande journalier avec soldes cash live."""
    # First-run : rediriger vers config initiale si aucune config n'existe
    config = ConfigInitiale.query.first()
    if not config:
        flash('Bienvenue ! Commencez par configurer les soldes initiaux de votre activité.', 'info')
        return redirect(url_for('config_initiale'))

    aujourd_hui = date.today()
    jour_iso = aujourd_hui.isoformat()

    # --- Opérations du jour ---
    ventes_jour = Vente.query.options(
        joinedload(Vente.lignes).joinedload(LigneVente.produit),
        joinedload(Vente.client)
    ).filter(
        db.func.date(Vente.date_vente) == jour_iso
    ).order_by(Vente.date_vente.desc()).all()
    achats_jour = Achat.query.options(
        joinedload(Achat.produit), joinedload(Achat.fournisseur)
    ).filter(
        db.func.date(Achat.date_achat) == jour_iso
    ).order_by(Achat.date_achat.desc()).all()

    ca_jour = round(sum(v.total_ttc for v in ventes_jour), 3)
    marge_jour = round(sum(v.total_marge for v in ventes_jour), 3)
    total_achats_jour = round(sum(a.total_achat for a in achats_jour), 3)

    # --- Soldes cash cumulés via helper partagé ---
    bal = get_cash_balances()
    solde_espece = bal['solde_espece']
    solde_cheque = bal['solde_cheque']
    solde_virement = bal['solde_virement']
    solde_global = bal['solde_global']
    total_pris_en_poche = bal['total_pris_en_poche']

    # --- Paiements du jour (pour le flux du jour) ---
    pv_jour = [p for p in bal['all_pv'] if p.date_paiement.date() == aujourd_hui]
    pdc_jour = [p for p in bal['all_pdc'] if p.date_paiement.date() == aujourd_hui]
    pa_jour = [p for p in bal['all_pa'] if p.date_paiement.date() == aujourd_hui]
    pdf_jour = [p for p in bal['all_pdf'] if p.date_paiement.date() == aujourd_hui]

    flux_entrees_jour = round(sum(p.montant for p in pv_jour) + sum(p.montant for p in pdc_jour), 3)
    flux_sorties_jour = round(sum(p.montant for p in pa_jour) + sum(p.montant for p in pdf_jour), 3)
    flux_net_jour = round(flux_entrees_jour - flux_sorties_jour, 3)

    # --- Dettes résumé ---
    tous_clients = Client.query.all()
    tous_fournisseurs = Fournisseur.query.all()
    total_du_clients = round(sum(c.total_du for c in tous_clients), 3)
    total_du_fournisseurs = round(sum(f.total_du for f in tous_fournisseurs), 3)

    # --- Stock ---
    stock_faible = Produit.query.filter(Produit.stock < 5).order_by(Produit.stock).all()
    tous_produits = Produit.query.all()
    valorisation_stock = round(sum(p.stock * p.prix_achat for p in tous_produits), 3)

    # 6 dernières ventes
    dernieres_ventes = ventes_jour[:6] if ventes_jour else \
        Vente.query.order_by(Vente.date_vente.desc()).limit(6).all()

    return render_template('dashboard.html',
        aujourd_hui=aujourd_hui,
        # Opérations jour
        ventes_jour=ventes_jour,
        achats_jour=achats_jour,
        ca_jour=ca_jour,
        marge_jour=marge_jour,
        total_achats_jour=total_achats_jour,
        flux_entrees_jour=flux_entrees_jour,
        flux_sorties_jour=flux_sorties_jour,
        flux_net_jour=flux_net_jour,
        # Soldes cash cumulés
        solde_espece=solde_espece,
        solde_cheque=solde_cheque,
        solde_virement=solde_virement,
        solde_global=solde_global,
        total_pris_en_poche=total_pris_en_poche,
        # Dettes
        total_du_clients=total_du_clients,
        total_du_fournisseurs=total_du_fournisseurs,
        # Stock
        stock_faible=stock_faible,
        valorisation_stock=valorisation_stock,
        # Ventes récentes
        dernieres_ventes=dernieres_ventes,
    )


# ---------------------------------------------------------------------------
# Produits - CRUD
# ---------------------------------------------------------------------------

@app.route('/produits')
@login_required
def produits():
    """Liste de tous les produits avec PUMP calculé depuis les achats réels."""
    tous_produits = Produit.query.order_by(Produit.operateur, Produit.valeur).all()

    # Calcul du PUMP (Prix Unitaire Moyen Pondéré) pour chaque produit
    pumps = {}
    nb_achats = {}
    for p in tous_produits:
        nb = Achat.query.filter_by(produit_id=p.id).count()
        nb_achats[p.id] = nb
        pumps[p.id] = calculate_pump(p.id)

    return render_template('produits.html',
        produits=tous_produits,
        pumps=pumps,
        nb_achats=nb_achats
    )


@app.route('/produits/ajouter', methods=['GET', 'POST'])
@login_required
def ajouter_produit():
    """Formulaire d'ajout d'un nouveau produit."""
    operateurs = ['Orange', 'Ooredoo', 'Tunisie Telecom']
    if request.method == 'POST':
        try:
            produit = Produit(
                operateur=request.form['operateur'],
                valeur=float(request.form['valeur']),
                prix_achat=float(request.form['prix_achat']),
                prix_vente=float(request.form['prix_vente']),
                stock=int(request.form['stock'])
            )
            db.session.add(produit)
            db.session.commit()
            flash(f'Produit {produit.operateur} {produit.valeur}DT ajouté avec succès.', 'success')
            return redirect(url_for('produits'))
        except Exception as e:
            db.session.rollback()
            flash(f'Erreur lors de l\'ajout : {str(e)}', 'danger')
    return render_template('produit_form.html', produit=None, operateurs=operateurs, action='Ajouter')


@app.route('/produits/modifier/<int:id>', methods=['GET', 'POST'])
@login_required
def modifier_produit(id):
    """Formulaire de modification d'un produit existant."""
    produit = Produit.query.get_or_404(id)
    operateurs = ['Orange', 'Ooredoo', 'Tunisie Telecom']
    if request.method == 'POST':
        try:
            produit.operateur = request.form['operateur']
            produit.valeur = float(request.form['valeur'])
            produit.prix_achat = float(request.form['prix_achat'])
            produit.prix_vente = float(request.form['prix_vente'])
            produit.stock = int(request.form['stock'])
            db.session.commit()
            flash(f'Produit mis à jour avec succès.', 'success')
            return redirect(url_for('produits'))
        except Exception as e:
            db.session.rollback()
            flash(f'Erreur lors de la modification : {str(e)}', 'danger')
    return render_template('produit_form.html', produit=produit, operateurs=operateurs, action='Modifier')


@app.route('/produits/supprimer/<int:id>', methods=['POST'])
@login_required
def supprimer_produit(id):
    """Suppression d'un produit (vérifie les dépendances)."""
    produit = Produit.query.get_or_404(id)
    
    # Vérifier les lignes de vente associées
    nb_lignes = LigneVente.query.filter_by(produit_id=id).count()
    if nb_lignes > 0:
        flash(f'Impossible de supprimer ce produit : {nb_lignes} ligne(s) de vente associée(s). Supprimez d\'abord les ventes concernées.', 'danger')
        return redirect(url_for('produits'))
    
    # Vérifier les achats associés
    nb_achats = Achat.query.filter_by(produit_id=id).count()
    if nb_achats > 0:
        flash(f'Impossible de supprimer ce produit : {nb_achats} achat(s) associé(s). Supprimez d\'abord l\'historique des achats.', 'warning')
        return redirect(url_for('produits'))
    
    try:
        db.session.delete(produit)
        db.session.commit()
        flash(f'Produit {produit.operateur} {produit.valeur}DT supprimé avec succès.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erreur lors de la suppression : {str(e)}', 'danger')
    
    return redirect(url_for('produits'))


# ---------------------------------------------------------------------------
# Ventes
# ---------------------------------------------------------------------------

@app.route('/ventes')
@login_required
def ventes():
    """Historique des ventes. Filtre par jour (défaut = aujourd'hui), navigation prev/next."""
    aujourd_hui = date.today()

    # Paramètre de jour (YYYY-MM-DD). Défaut : aujourd'hui.
    jour_str = request.args.get('jour', aujourd_hui.isoformat())
    try:
        jour = date.fromisoformat(jour_str)
    except ValueError:
        jour = aujourd_hui

    # Filtre de période optionnel (vues étendues via le formulaire)
    date_debut = request.args.get('date_debut', '')
    date_fin   = request.args.get('date_fin', '')

    _vente_opts = [joinedload(Vente.lignes).joinedload(LigneVente.produit), joinedload(Vente.client)]

    if date_debut or date_fin:
        # Mode "plage de dates" : ignorer le filtre par jour
        query = Vente.query.options(*_vente_opts)
        if date_debut:
            query = query.filter(db.func.date(Vente.date_vente) >= date_debut)
        if date_fin:
            query = query.filter(db.func.date(Vente.date_vente) <= date_fin)
        toutes_ventes = query.order_by(Vente.date_vente.desc()).all()
        jour_actif = None
    else:
        # Mode "jour" : afficher uniquement les ventes du jour sélectionné
        toutes_ventes = Vente.query.options(*_vente_opts).filter(
            db.func.date(Vente.date_vente) == jour.isoformat()
        ).order_by(Vente.date_vente.desc()).all()
        jour_actif = jour
        date_debut = ''
        date_fin   = ''

    # Jours précédent et suivant pour la navigation
    jour_precedent = (jour - timedelta(days=1)).isoformat() if jour_actif else ''
    jour_suivant   = (jour + timedelta(days=1)).isoformat() if jour_actif else ''
    peut_aller_demain = (jour < aujourd_hui) if jour_actif else False

    return render_template('ventes.html',
        ventes=toutes_ventes,
        date_debut=date_debut,
        date_fin=date_fin,
        jour_actif=jour_actif,
        aujourd_hui=aujourd_hui,
        jour_precedent=jour_precedent,
        jour_suivant=jour_suivant,
        peut_aller_demain=peut_aller_demain
    )


@app.route('/ventes/nouvelle', methods=['GET', 'POST'])
@login_required
def nouvelle_vente():
    """Enregistrer une nouvelle vente."""
    produits_dispo = Produit.query.order_by(Produit.operateur, Produit.valeur).all()
    tous_clients = Client.query.order_by(Client.nom).all()

    if request.method == 'POST':
        produit_ids  = request.form.getlist('produit_id[]')
        quantites    = request.form.getlist('quantite[]')
        prix_ventes  = request.form.getlist('prix_vente_unitaire[]')
        client_id_str = request.form.get('client_id', '').strip()
        montant_paye_str = request.form.get('montant_paye', '').strip()

        if not produit_ids or all(q == '0' for q in quantites):
            flash('Veuillez sélectionner au moins un produit.', 'warning')
            return render_template('vente_form.html', produits=produits_dispo, clients=tous_clients)

        try:
            client_id = int(client_id_str) if client_id_str else None
            mode_paiement = request.form.get('mode_paiement', 'espece').strip()

            vente = Vente(date_vente=datetime.now(), client_id=client_id, mode_paiement=mode_paiement)
            db.session.add(vente)
            db.session.flush()

            total_ttc = 0.0
            total_marge = 0.0

            for pid, qte_str, pv_str in zip(produit_ids, quantites, prix_ventes):
                qte = int(qte_str)
                if qte <= 0:
                    continue
                produit = Produit.query.get(int(pid))
                if not produit:
                    continue
                if produit.stock < qte:
                    flash(f'Stock insuffisant pour {produit.operateur} {produit.valeur}DT (stock: {produit.stock}).', 'danger')
                    db.session.rollback()
                    return render_template('vente_form.html', produits=produits_dispo, clients=tous_clients)

                try:
                    prix_vente_saisi = round(float(pv_str), 3)
                except (ValueError, TypeError):
                    prix_vente_saisi = produit.prix_vente

                pump = calculate_pump(produit.id)

                total_ligne = round(qte * prix_vente_saisi, 3)
                marge_ligne = round(qte * (prix_vente_saisi - pump), 3)

                ligne = LigneVente(
                    vente_id=vente.id,
                    produit_id=produit.id,
                    quantite=qte,
                    prix_vente_unitaire=prix_vente_saisi,
                    prix_achat_unitaire=pump,
                    total_ligne=total_ligne,
                    marge_ligne=marge_ligne
                )
                db.session.add(ligne)
                produit.stock -= qte
                total_ttc += total_ligne
                total_marge += marge_ligne

            if total_ttc == 0:
                db.session.rollback()
                flash('Aucune ligne de vente valide (vérifiez le stock disponible).', 'warning')
                return render_template('vente_form.html', produits=produits_dispo, clients=tous_clients)

            vente.total_ttc = round(total_ttc, 3)
            vente.total_marge = round(total_marge, 3)

            # Gestion du paiement
            try:
                montant_paye = round(float(montant_paye_str), 3) if montant_paye_str else round(total_ttc, 3)
            except (ValueError, TypeError):
                montant_paye = round(total_ttc, 3)
            montant_paye = min(montant_paye, round(total_ttc, 3))  # ne peut pas dépasser le total
            vente.montant_paye = montant_paye

            if montant_paye >= round(total_ttc, 3):
                vente.statut_paiement = 'complet'
            elif montant_paye > 0:
                vente.statut_paiement = 'partiel'
            else:
                vente.statut_paiement = 'impaye'

            # Enregistrer le paiement initial comme versement
            if montant_paye > 0:
                paiement = PaiementVente(
                    vente_id=vente.id,
                    montant=montant_paye,
                    mode_paiement=mode_paiement,
                    note='Paiement initial'
                )
                db.session.add(paiement)

            db.session.commit()
            reste = vente.reste_a_payer
            msg = f'Vente #{vente.id} enregistrée. Total : {vente.total_ttc} DT'
            if reste > 0:
                msg += f' | Reste à payer : {reste} DT'
            flash(msg, 'success')
            return redirect(url_for('dashboard'))

        except Exception as e:
            db.session.rollback()
            flash(f'Erreur lors de la vente : {str(e)}', 'danger')

    return render_template('vente_form.html', produits=produits_dispo, clients=tous_clients)


@app.route('/ventes/detail/<int:id>')
@login_required
def detail_vente(id):
    """Détail d'une vente avec ses lignes."""
    vente = Vente.query.get_or_404(id)
    return render_template('vente_detail.html', vente=vente)


@app.route('/ventes/supprimer/<int:id>', methods=['POST'])
@login_required
def supprimer_vente(id):
    """Annulation d'une vente (remet le stock)."""
    vente = Vente.query.get_or_404(id)
    try:
        # Remettre le stock pour chaque ligne
        for ligne in vente.lignes:
            produit = Produit.query.get(ligne.produit_id)
            if produit:
                produit.stock += ligne.quantite
        db.session.delete(vente)
        db.session.commit()
        flash('Vente annulée et stock restauré.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erreur lors de l\'annulation : {str(e)}', 'danger')
    return redirect(url_for('ventes'))


# ---------------------------------------------------------------------------
# Achats (entrée stock)
# ---------------------------------------------------------------------------

@app.route('/achats')
@login_required
def achats():
    """Historique de tous les achats."""
    tous_achats = Achat.query.order_by(Achat.date_achat.desc()).all()
    return render_template('achats.html', achats=tous_achats)


@app.route('/achats/nouveau', methods=['GET', 'POST'])
@login_required
def nouvel_achat():
    """Enregistrer un ou plusieurs achats (entrée de stock) via grille multi-produits."""
    tous_produits = Produit.query.order_by(Produit.operateur, Produit.valeur).all()
    tous_fournisseurs = Fournisseur.query.order_by(Fournisseur.nom).all()

    if request.method == 'POST':
        produit_ids = request.form.getlist('produit_id[]')
        quantites = request.form.getlist('quantite[]')
        prix_achats = request.form.getlist('prix_achat_unitaire[]')
        note = request.form.get('note', '').strip()
        fournisseur_id_str = request.form.get('fournisseur_id', '').strip()
        fournisseur_id = int(fournisseur_id_str) if fournisseur_id_str else None
        mode_paiement = request.form.get('mode_paiement', 'espece').strip()
        montant_paye_str = request.form.get('montant_paye', '').strip()

        if not produit_ids or all(q == '0' for q in quantites):
            flash('Veuillez saisir une quantité pour au moins un produit.', 'warning')
            return render_template('achat_form.html', produits=tous_produits,
                                   fournisseurs=tous_fournisseurs, achat=None, action='Ajouter')

        try:
            grand_total = 0.0
            achats_crees = []

            for pid, qte_str, pa_str in zip(produit_ids, quantites, prix_achats):
                qte = int(qte_str)
                if qte <= 0:
                    continue
                prix_achat_unitaire = round(float(pa_str), 3)
                produit = Produit.query.get(int(pid))
                if not produit:
                    continue

                total = round(qte * prix_achat_unitaire, 3)
                grand_total += total

                achat = Achat(
                    produit_id=produit.id,
                    fournisseur_id=fournisseur_id,
                    date_achat=datetime.now(),
                    quantite=qte,
                    prix_achat_unitaire=prix_achat_unitaire,
                    total_achat=total,
                    note=note if note else None,
                    montant_paye=total,
                    statut_paiement='complet',
                    mode_paiement=mode_paiement
                )
                db.session.add(achat)
                produit.stock += qte
                produit.prix_achat = prix_achat_unitaire
                achats_crees.append(achat)

            grand_total = round(grand_total, 3)

            # Répartir le paiement global sur les achats créés
            if montant_paye_str:
                paye_global = min(round(float(montant_paye_str), 3), grand_total)
            else:
                paye_global = grand_total

            reste_a_distribuer = paye_global
            for achat in achats_crees:
                part = min(reste_a_distribuer, achat.total_achat)
                achat.montant_paye = round(part, 3)
                reste_a_distribuer = round(reste_a_distribuer - part, 3)
                if achat.montant_paye >= achat.total_achat:
                    achat.statut_paiement = 'complet'
                elif achat.montant_paye > 0:
                    achat.statut_paiement = 'partiel'
                else:
                    achat.statut_paiement = 'impaye'

            db.session.flush()

            # Enregistrer les versements initiaux
            for achat in achats_crees:
                if achat.montant_paye > 0:
                    p_achat = PaiementAchat(
                        achat_id=achat.id,
                        montant=achat.montant_paye,
                        mode_paiement=mode_paiement,
                        note='Versement initial'
                    )
                    db.session.add(p_achat)

            db.session.commit()
            nb = len(achats_crees)
            flash(f'{nb} achat(s) enregistré(s). Total : {grand_total} DT', 'success')
            return redirect(url_for('achats'))

        except Exception as e:
            db.session.rollback()
            flash(f'Erreur lors de l\'achat : {str(e)}', 'danger')

    return render_template('achat_form.html', produits=tous_produits,
                           fournisseurs=tous_fournisseurs, achat=None, action='Ajouter')


@app.route('/achats/modifier/<int:id>', methods=['GET', 'POST'])
@login_required
def modifier_achat(id):
    """Modifier un achat existant."""
    achat = Achat.query.get_or_404(id)
    tous_produits = Produit.query.order_by(Produit.operateur, Produit.valeur).all()
    tous_fournisseurs = Fournisseur.query.order_by(Fournisseur.nom).all()

    if request.method == 'POST':
        try:
            ancien_produit_id = achat.produit_id
            ancienne_quantite = achat.quantite

            nouveau_produit_id = int(request.form['produit_id'])
            nouvelle_quantite = int(request.form['quantite'])
            nouveau_prix = float(request.form['prix_achat_unitaire'])
            note = request.form.get('note', '').strip()
            fournisseur_id_str = request.form.get('fournisseur_id', '').strip()
            fournisseur_id = int(fournisseur_id_str) if fournisseur_id_str else None

            ancien_produit = Produit.query.get(ancien_produit_id)
            if ancien_produit:
                ancien_produit.stock -= ancienne_quantite

            nouveau_total = round(nouvelle_quantite * nouveau_prix, 3)
            achat.produit_id = nouveau_produit_id
            achat.fournisseur_id = fournisseur_id
            achat.quantite = nouvelle_quantite
            achat.prix_achat_unitaire = nouveau_prix
            achat.total_achat = nouveau_total
            achat.note = note if note else None
            # Recalculer statut paiement après modif du total
            if achat.montant_paye >= nouveau_total:
                achat.statut_paiement = 'complet'
                achat.montant_paye = nouveau_total
            elif achat.montant_paye > 0:
                achat.statut_paiement = 'partiel'
            else:
                achat.statut_paiement = 'impaye'

            nouveau_produit = Produit.query.get(nouveau_produit_id)
            if nouveau_produit:
                nouveau_produit.stock += nouvelle_quantite
                nouveau_produit.prix_achat = nouveau_prix

            db.session.commit()
            flash(f'Achat #{achat.id} modifié avec succès.', 'success')
            return redirect(url_for('achats'))

        except Exception as e:
            db.session.rollback()
            flash(f'Erreur lors de la modification : {str(e)}', 'danger')

    return render_template('achat_form.html', produits=tous_produits,
                           fournisseurs=tous_fournisseurs, achat=achat, action='Modifier')


@app.route('/achats/supprimer/<int:id>', methods=['POST'])
@login_required
def supprimer_achat(id):
    """Supprimer un achat et ajuster le stock."""
    achat = Achat.query.get_or_404(id)
    try:
        # Retirer la quantité du stock
        produit = Produit.query.get(achat.produit_id)
        if produit:
            produit.stock -= achat.quantite
            if produit.stock < 0:
                flash(f'Attention : le stock de {produit.operateur} {produit.valeur}DT est devenu négatif ({produit.stock}).', 'warning')
        
        db.session.delete(achat)
        db.session.commit()
        flash(f'Achat #{achat.id} supprimé. Stock ajusté (-{achat.quantite} unités).', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erreur lors de la suppression : {str(e)}', 'danger')
    
    return redirect(url_for('achats'))


# ---------------------------------------------------------------------------
# Comptabilité
# ---------------------------------------------------------------------------

@app.route('/comptabilite')
@login_required
def comptabilite():
    """Page de comptabilité : CA, bénéfice, breakdown par opérateur, top produits, stock valorisé."""
    # Période par défaut : mois en cours
    aujourd_hui = date.today()
    date_debut_defaut = aujourd_hui.replace(day=1).isoformat()
    date_fin_defaut = aujourd_hui.isoformat()

    date_debut = request.args.get('date_debut', date_debut_defaut)
    date_fin   = request.args.get('date_fin',   date_fin_defaut)

    # Ventes sur la période sélectionnée
    ventes_periode = Vente.query.filter(
        db.func.date(Vente.date_vente) >= date_debut,
        db.func.date(Vente.date_vente) <= date_fin
    ).order_by(Vente.date_vente).all()

    # KPIs globaux
    ca_total      = round(sum(v.total_ttc   for v in ventes_periode), 3)
    benefice_total = round(sum(v.total_marge for v in ventes_periode), 3)
    cout_total    = round(ca_total - benefice_total, 3)
    taux_marge    = round((benefice_total / ca_total * 100) if ca_total > 0 else 0, 1)

    # Breakdown par opérateur
    op_data = defaultdict(lambda: {'ca': 0.0, 'benefice': 0.0, 'qte_vendue': 0, 'nb_ventes': 0})
    for vente in ventes_periode:
        for ligne in vente.lignes:
            op = ligne.produit.operateur if ligne.produit else 'Inconnu'
            op_data[op]['ca']         += ligne.total_ligne
            op_data[op]['benefice']   += ligne.marge_ligne
            op_data[op]['qte_vendue'] += ligne.quantite
            op_data[op]['nb_ventes']  += 1

    stats_operateurs = []
    for op, data in sorted(op_data.items()):
        pct = round((data['ca'] / ca_total * 100) if ca_total > 0 else 0, 1)
        stats_operateurs.append({
            'operateur':   op,
            'ca':          round(data['ca'], 3),
            'benefice':    round(data['benefice'], 3),
            'qte_vendue':  data['qte_vendue'],
            'nb_ventes':   data['nb_ventes'],
            'pct_ca':      pct
        })

    # Statistiques journalières
    jour_data = defaultdict(lambda: {'ca': 0.0, 'benefice': 0.0, 'nb_ventes': 0})
    for vente in ventes_periode:
        jour = vente.date_vente.strftime('%d/%m/%Y')
        jour_data[jour]['ca']        += vente.total_ttc
        jour_data[jour]['benefice']  += vente.total_marge
        jour_data[jour]['nb_ventes'] += 1

    stats_journalier = [
        {
            'date':      jour,
            'ca':        round(data['ca'], 3),
            'benefice':  round(data['benefice'], 3),
            'nb_ventes': data['nb_ventes']
        }
        for jour, data in sorted(jour_data.items(), reverse=True)
    ]

    # Top 10 produits les plus vendus (quantité) sur la période
    produit_data = defaultdict(lambda: {'qte': 0, 'ca': 0.0, 'marge': 0.0, 'operateur': '', 'valeur': 0})
    for vente in ventes_periode:
        for ligne in vente.lignes:
            pid = ligne.produit_id
            produit_data[pid]['qte']      += ligne.quantite
            produit_data[pid]['ca']       += ligne.total_ligne
            produit_data[pid]['marge']    += ligne.marge_ligne
            if ligne.produit:
                produit_data[pid]['operateur'] = ligne.produit.operateur
                produit_data[pid]['valeur']    = ligne.produit.valeur

    top_produits = sorted(
        [
            {
                'operateur': d['operateur'],
                'valeur':    d['valeur'],
                'qte':       d['qte'],
                'ca':        round(d['ca'], 3),
                'marge':     round(d['marge'], 3)
            }
            for d in produit_data.values()
        ],
        key=lambda x: x['qte'],
        reverse=True
    )[:10]

    # Valorisation du stock actuel
    stock_valorise = Produit.query.filter(Produit.stock > 0)\
        .order_by(Produit.operateur, Produit.valeur).all()
    valeur_stock_total = round(sum(p.stock * p.prix_vente for p in stock_valorise), 3)
    valeur_stock_achat = round(sum(p.stock * p.prix_achat for p in stock_valorise), 3)

    # -----------------------------------------------------------------------
    # Balance générale sur la période (cash flow par mode de paiement)
    # -----------------------------------------------------------------------
    # Paiements sur la période
    pv_per = PaiementVente.query.filter(
        db.func.date(PaiementVente.date_paiement) >= date_debut,
        db.func.date(PaiementVente.date_paiement) <= date_fin).all()
    pdc_per = PaiementDetteClient.query.filter(
        db.func.date(PaiementDetteClient.date_paiement) >= date_debut,
        db.func.date(PaiementDetteClient.date_paiement) <= date_fin).all()
    pa_per = PaiementAchat.query.filter(
        db.func.date(PaiementAchat.date_paiement) >= date_debut,
        db.func.date(PaiementAchat.date_paiement) <= date_fin).all()
    pdf_per = PaiementDetteFournisseur.query.filter(
        db.func.date(PaiementDetteFournisseur.date_paiement) >= date_debut,
        db.func.date(PaiementDetteFournisseur.date_paiement) <= date_fin).all()

    cf_entrees_espece   = round(_sum_by_mode(pv_per, 'espece')   + _sum_by_mode(pdc_per, 'espece'), 3)
    cf_entrees_cheque   = round(_sum_by_mode(pv_per, 'cheque')   + _sum_by_mode(pdc_per, 'cheque'), 3)
    cf_entrees_virement = round(_sum_by_mode(pv_per, 'virement') + _sum_by_mode(pdc_per, 'virement'), 3)
    cf_entrees_total    = round(cf_entrees_espece + cf_entrees_cheque + cf_entrees_virement, 3)

    cf_sorties_espece   = round(_sum_by_mode(pa_per, 'espece')   + _sum_by_mode(pdf_per, 'espece'), 3)
    cf_sorties_cheque   = round(_sum_by_mode(pa_per, 'cheque')   + _sum_by_mode(pdf_per, 'cheque'), 3)
    cf_sorties_virement = round(_sum_by_mode(pa_per, 'virement') + _sum_by_mode(pdf_per, 'virement'), 3)
    cf_sorties_total    = round(cf_sorties_espece + cf_sorties_cheque + cf_sorties_virement, 3)

    cf_net_espece   = round(cf_entrees_espece   - cf_sorties_espece, 3)
    cf_net_cheque   = round(cf_entrees_cheque   - cf_sorties_cheque, 3)
    cf_net_virement = round(cf_entrees_virement - cf_sorties_virement, 3)
    cf_net_total    = round(cf_net_espece + cf_net_cheque + cf_net_virement, 3)

    return render_template('comptabilite.html',
        date_debut=date_debut,
        date_fin=date_fin,
        ca_total=ca_total,
        benefice_total=benefice_total,
        cout_total=cout_total,
        taux_marge=taux_marge,
        stats_operateurs=stats_operateurs,
        stats_journalier=stats_journalier,
        top_produits=top_produits,
        stock_valorise=stock_valorise,
        valeur_stock_total=valeur_stock_total,
        valeur_stock_achat=valeur_stock_achat,
        # Cash flow période
        cf_entrees_espece=cf_entrees_espece,
        cf_entrees_cheque=cf_entrees_cheque,
        cf_entrees_virement=cf_entrees_virement,
        cf_entrees_total=cf_entrees_total,
        cf_sorties_espece=cf_sorties_espece,
        cf_sorties_cheque=cf_sorties_cheque,
        cf_sorties_virement=cf_sorties_virement,
        cf_sorties_total=cf_sorties_total,
        cf_net_espece=cf_net_espece,
        cf_net_cheque=cf_net_cheque,
        cf_net_virement=cf_net_virement,
        cf_net_total=cf_net_total,
    )


# ---------------------------------------------------------------------------
# Paiements (versements sur ventes)
# ---------------------------------------------------------------------------

@app.route('/ventes/<int:id>/paiement', methods=['POST'])
@login_required
def ajouter_paiement(id):
    """Enregistrer un versement supplémentaire sur une vente."""
    vente = Vente.query.get_or_404(id)
    try:
        montant = round(float(request.form['montant']), 3)
        note = request.form.get('note', '').strip()
        if montant <= 0:
            flash('Le montant doit être supérieur à 0.', 'warning')
            return redirect(url_for('detail_vente', id=id))
        if montant > vente.reste_a_payer:
            montant = vente.reste_a_payer

        mode_paiement = request.form.get('mode_paiement', 'espece').strip()
        paiement = PaiementVente(
            vente_id=vente.id,
            montant=montant,
            mode_paiement=mode_paiement,
            note=note if note else None
        )
        db.session.add(paiement)
        vente.montant_paye = round(vente.montant_paye + montant, 3)
        update_payment_status(vente, 'total_ttc')
        db.session.commit()
        flash(f'Versement de {montant} DT enregistré. Reste : {vente.reste_a_payer} DT', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erreur : {str(e)}', 'danger')
    return redirect(url_for('detail_vente', id=id))


# ---------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------

@app.route('/clients')
@login_required
def clients():
    """Liste de tous les clients."""
    tous_clients = Client.query.order_by(Client.nom).all()
    return render_template('clients.html', clients=tous_clients)


@app.route('/clients/ajouter', methods=['GET', 'POST'])
@login_required
def ajouter_client():
    tous_produits = Produit.query.order_by(Produit.operateur, Produit.valeur).all()
    if request.method == 'POST':
        try:
            dette_str = request.form.get('dette_anterieure', '').strip()
            dette_ant = round(float(dette_str), 3) if dette_str else 0.0
            client = Client(
                nom=request.form['nom'].strip(),
                telephone=request.form.get('telephone', '').strip() or None,
                note=request.form.get('note', '').strip() or None,
                dette_anterieure=dette_ant
            )
            db.session.add(client)
            db.session.flush()
            # Enregistrer les prix personnalisés
            for p in tous_produits:
                key = f'prix_{p.id}'
                val = request.form.get(key, '').strip()
                if val:
                    prix = PrixClientProduit(
                        client_id=client.id,
                        produit_id=p.id,
                        prix_vente=round(float(val), 3)
                    )
                    db.session.add(prix)
            db.session.commit()
            flash(f'Client {client.nom} ajouté.', 'success')
            return redirect(url_for('clients'))
        except Exception as e:
            db.session.rollback()
            flash(f'Erreur : {str(e)}', 'danger')
    return render_template('client_form.html', client=None, produits=tous_produits, action='Ajouter')


@app.route('/clients/modifier/<int:id>', methods=['GET', 'POST'])
@login_required
def modifier_client(id):
    client = Client.query.get_or_404(id)
    tous_produits = Produit.query.order_by(Produit.operateur, Produit.valeur).all()
    if request.method == 'POST':
        try:
            client.nom = request.form['nom'].strip()
            client.telephone = request.form.get('telephone', '').strip() or None
            client.note = request.form.get('note', '').strip() or None
            dette_str = request.form.get('dette_anterieure', '').strip()
            client.dette_anterieure = round(float(dette_str), 3) if dette_str else 0.0
            # Mettre à jour les prix : supprimer les anciens et remettre
            PrixClientProduit.query.filter_by(client_id=client.id).delete()
            for p in tous_produits:
                key = f'prix_{p.id}'
                val = request.form.get(key, '').strip()
                if val:
                    prix = PrixClientProduit(
                        client_id=client.id,
                        produit_id=p.id,
                        prix_vente=round(float(val), 3)
                    )
                    db.session.add(prix)
            db.session.commit()
            flash(f'Client {client.nom} mis à jour.', 'success')
            return redirect(url_for('clients'))
        except Exception as e:
            db.session.rollback()
            flash(f'Erreur : {str(e)}', 'danger')
    # Construire dict prix existants
    prix_existants = {pp.produit_id: pp.prix_vente for pp in client.prix_produits}
    return render_template('client_form.html', client=client, produits=tous_produits,
                           prix_existants=prix_existants, action='Modifier')


@app.route('/clients/supprimer/<int:id>', methods=['POST'])
@login_required
def supprimer_client(id):
    client = Client.query.get_or_404(id)
    try:
        # Détacher les ventes (ne pas les supprimer)
        Vente.query.filter_by(client_id=id).update({'client_id': None})
        db.session.delete(client)
        db.session.commit()
        flash(f'Client {client.nom} supprimé.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erreur : {str(e)}', 'danger')
    return redirect(url_for('clients'))


@app.route('/clients/detail/<int:id>')
@login_required
def detail_client(id):
    client = Client.query.get_or_404(id)
    ventes = Vente.query.filter_by(client_id=id).order_by(Vente.date_vente.desc()).all()
    tous_produits = Produit.query.order_by(Produit.operateur, Produit.valeur).all()
    prix_map = {pp.produit_id: pp.prix_vente for pp in client.prix_produits}
    return render_template('client_detail.html', client=client, ventes=ventes,
                           tous_produits=tous_produits, prix_map=prix_map)


# ---------------------------------------------------------------------------
# API JSON : prix client pour un produit (utilisé par vente_form JS)
# ---------------------------------------------------------------------------

@app.route('/api/client/<int:client_id>/prix')
@login_required
def api_client_prix(client_id):
    prix = PrixClientProduit.query.filter_by(client_id=client_id).all()
    return jsonify({str(p.produit_id): p.prix_vente for p in prix})


# ---------------------------------------------------------------------------
# Fournisseurs
# ---------------------------------------------------------------------------

@app.route('/fournisseurs')
@login_required
def fournisseurs():
    """Liste de tous les fournisseurs."""
    tous_fournisseurs = Fournisseur.query.order_by(Fournisseur.nom).all()
    return render_template('fournisseurs.html', fournisseurs=tous_fournisseurs)


@app.route('/fournisseurs/ajouter', methods=['GET', 'POST'])
@login_required
def ajouter_fournisseur():
    tous_produits = Produit.query.order_by(Produit.operateur, Produit.valeur).all()
    if request.method == 'POST':
        try:
            dette_str = request.form.get('dette_anterieure', '').strip()
            f = Fournisseur(
                nom=request.form['nom'].strip(),
                telephone=request.form.get('telephone', '').strip() or None,
                note=request.form.get('note', '').strip() or None,
                dette_anterieure=round(float(dette_str), 3) if dette_str else 0.0
            )
            db.session.add(f)
            db.session.flush()
            for p in tous_produits:
                key = f'prix_{p.id}'
                val = request.form.get(key, '').strip()
                if val:
                    prix = PrixFournisseurProduit(
                        fournisseur_id=f.id,
                        produit_id=p.id,
                        prix_achat=round(float(val), 3)
                    )
                    db.session.add(prix)
            db.session.commit()
            flash(f'Fournisseur {f.nom} ajouté.', 'success')
            return redirect(url_for('fournisseurs'))
        except Exception as e:
            db.session.rollback()
            flash(f'Erreur : {str(e)}', 'danger')
    return render_template('fournisseur_form.html', fournisseur=None, produits=tous_produits, action='Ajouter')


@app.route('/fournisseurs/modifier/<int:id>', methods=['GET', 'POST'])
@login_required
def modifier_fournisseur(id):
    f = Fournisseur.query.get_or_404(id)
    tous_produits = Produit.query.order_by(Produit.operateur, Produit.valeur).all()
    if request.method == 'POST':
        try:
            f.nom = request.form['nom'].strip()
            f.telephone = request.form.get('telephone', '').strip() or None
            f.note = request.form.get('note', '').strip() or None
            dette_str = request.form.get('dette_anterieure', '').strip()
            f.dette_anterieure = round(float(dette_str), 3) if dette_str else 0.0
            PrixFournisseurProduit.query.filter_by(fournisseur_id=f.id).delete()
            for p in tous_produits:
                key = f'prix_{p.id}'
                val = request.form.get(key, '').strip()
                if val:
                    prix = PrixFournisseurProduit(
                        fournisseur_id=f.id,
                        produit_id=p.id,
                        prix_achat=round(float(val), 3)
                    )
                    db.session.add(prix)
            db.session.commit()
            flash(f'Fournisseur {f.nom} mis à jour.', 'success')
            return redirect(url_for('fournisseurs'))
        except Exception as e:
            db.session.rollback()
            flash(f'Erreur : {str(e)}', 'danger')
    prix_existants = {pp.produit_id: pp.prix_achat for pp in f.prix_produits}
    return render_template('fournisseur_form.html', fournisseur=f, produits=tous_produits,
                           prix_existants=prix_existants, action='Modifier')


@app.route('/fournisseurs/supprimer/<int:id>', methods=['POST'])
@login_required
def supprimer_fournisseur(id):
    f = Fournisseur.query.get_or_404(id)
    try:
        Achat.query.filter_by(fournisseur_id=id).update({'fournisseur_id': None})
        db.session.delete(f)
        db.session.commit()
        flash(f'Fournisseur {f.nom} supprimé.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erreur : {str(e)}', 'danger')
    return redirect(url_for('fournisseurs'))


@app.route('/fournisseurs/detail/<int:id>')
@login_required
def detail_fournisseur(id):
    f = Fournisseur.query.get_or_404(id)
    achats_f = Achat.query.filter_by(fournisseur_id=id).order_by(Achat.date_achat.desc()).all()
    tous_produits = Produit.query.order_by(Produit.operateur, Produit.valeur).all()
    prix_map = {pp.produit_id: pp.prix_achat for pp in f.prix_produits}
    return render_template('fournisseur_detail.html', fournisseur=f, achats=achats_f,
                           tous_produits=tous_produits, prix_map=prix_map)


@app.route('/api/fournisseur/<int:fournisseur_id>/prix')
@login_required
def api_fournisseur_prix(fournisseur_id):
    prix = PrixFournisseurProduit.query.filter_by(fournisseur_id=fournisseur_id).all()
    return jsonify({str(p.produit_id): p.prix_achat for p in prix})


# ---------------------------------------------------------------------------
# Paiements achats (règlements fournisseurs)
# ---------------------------------------------------------------------------

@app.route('/achats/<int:id>/paiement', methods=['POST'])
@login_required
def ajouter_paiement_achat(id):
    """Enregistrer un versement fournisseur sur un achat."""
    achat = Achat.query.get_or_404(id)
    try:
        montant = round(float(request.form['montant']), 3)
        note = request.form.get('note', '').strip()
        if montant <= 0:
            flash('Le montant doit être supérieur à 0.', 'warning')
            return redirect(url_for('detail_achat', id=id))
        if montant > achat.reste_a_payer:
            montant = achat.reste_a_payer
        mode_paiement = request.form.get('mode_paiement', 'espece').strip()
        p = PaiementAchat(
            achat_id=achat.id,
            montant=montant,
            mode_paiement=mode_paiement,
            note=note if note else None
        )
        db.session.add(p)
        achat.montant_paye = round(achat.montant_paye + montant, 3)
        update_payment_status(achat, 'total_achat')
        db.session.commit()
        flash(f'Versement de {montant} DT enregistré. Reste : {achat.reste_a_payer} DT', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erreur : {str(e)}', 'danger')
    return redirect(url_for('detail_achat', id=id))


@app.route('/achats/detail/<int:id>')
@login_required
def detail_achat(id):
    """Détail d'un achat avec historique des versements."""
    achat = Achat.query.get_or_404(id)
    return render_template('achat_detail.html', achat=achat)


# ---------------------------------------------------------------------------
# Caisse du jour (état de caisse espèces)
# ---------------------------------------------------------------------------

@app.route('/caisse')
@login_required
def caisse_jour():
    """État de caisse pour la journée sélectionnée avec solde d'ouverture cumulé."""
    aujourd_hui = date.today()
    jour_str = request.args.get('jour', aujourd_hui.isoformat())
    try:
        jour = date.fromisoformat(jour_str)
    except ValueError:
        jour = aujourd_hui

    jour_precedent = (jour - timedelta(days=1)).isoformat()
    jour_suivant = (jour + timedelta(days=1)).isoformat()
    peut_aller_demain = jour < aujourd_hui
    jour_iso = jour.isoformat()

    # --- Configuration initiale (soldes de départ) ---
    config = ConfigInitiale.query.first()
    solde_espece_init = config.solde_espece_initial if config else 0.0
    solde_cheque_init = config.solde_cheque_initial if config else 0.0
    solde_banque_init = config.solde_banque_initial if config else 0.0

    # ===================================================================
    # SOLDE D'OUVERTURE = config initiale + tout ce qui s'est passé AVANT ce jour
    # ===================================================================
    pv_avant  = PaiementVente.query.filter(db.func.date(PaiementVente.date_paiement) < jour_iso).all()
    pdc_avant = PaiementDetteClient.query.filter(db.func.date(PaiementDetteClient.date_paiement) < jour_iso).all()
    pa_avant  = PaiementAchat.query.filter(db.func.date(PaiementAchat.date_paiement) < jour_iso).all()
    pdf_avant = PaiementDetteFournisseur.query.filter(db.func.date(PaiementDetteFournisseur.date_paiement) < jour_iso).all()

    # Pris en poche avant ce jour (on considère le mois < mois du jour sélectionné)
    total_pris_en_poche = round(sum(b.pris_en_poche for b in Bilan.query.all()), 3)

    ouv_espece   = round(solde_espece_init + _sum_by_mode(pv_avant, 'espece') + _sum_by_mode(pdc_avant, 'espece')
                        - _sum_by_mode(pa_avant, 'espece') - _sum_by_mode(pdf_avant, 'espece')
                        - total_pris_en_poche, 3)
    ouv_cheque   = round(solde_cheque_init + _sum_by_mode(pv_avant, 'cheque') + _sum_by_mode(pdc_avant, 'cheque')
                        - _sum_by_mode(pa_avant, 'cheque') - _sum_by_mode(pdf_avant, 'cheque'), 3)
    ouv_virement = round(solde_banque_init + _sum_by_mode(pv_avant, 'virement') + _sum_by_mode(pdc_avant, 'virement')
                        - _sum_by_mode(pa_avant, 'virement') - _sum_by_mode(pdf_avant, 'virement'), 3)
    ouv_global   = round(ouv_espece + ouv_cheque + ouv_virement, 3)

    # ===================================================================
    # MOUVEMENTS DU JOUR
    # ===================================================================
    ventes_jour = Vente.query.filter(
        db.func.date(Vente.date_vente) == jour_iso
    ).order_by(Vente.date_vente.desc()).all()
    achats_jour = Achat.query.filter(
        db.func.date(Achat.date_achat) == jour_iso
    ).order_by(Achat.date_achat.desc()).all()

    paiements_ventes_jour = PaiementVente.query.filter(
        db.func.date(PaiementVente.date_paiement) == jour_iso).all()
    paiements_achats_jour = PaiementAchat.query.filter(
        db.func.date(PaiementAchat.date_paiement) == jour_iso).all()
    paiements_dette_client_jour = PaiementDetteClient.query.filter(
        db.func.date(PaiementDetteClient.date_paiement) == jour_iso).all()
    paiements_dette_fourn_jour = PaiementDetteFournisseur.query.filter(
        db.func.date(PaiementDetteFournisseur.date_paiement) == jour_iso).all()

    # Entrées du jour par mode
    entrees_espece_ventes = _sum_by_mode(paiements_ventes_jour, 'espece')
    entrees_espece_dettes_clients = _sum_by_mode(paiements_dette_client_jour, 'espece')
    total_entrees_espece = round(entrees_espece_ventes + entrees_espece_dettes_clients, 3)

    entrees_cheque = round(
        _sum_by_mode(paiements_ventes_jour, 'cheque') + _sum_by_mode(paiements_dette_client_jour, 'cheque'), 3)
    entrees_virement = round(
        _sum_by_mode(paiements_ventes_jour, 'virement') + _sum_by_mode(paiements_dette_client_jour, 'virement'), 3)
    total_entrees = round(total_entrees_espece + entrees_cheque + entrees_virement, 3)

    # Sorties du jour par mode
    sorties_espece_achats = _sum_by_mode(paiements_achats_jour, 'espece')
    sorties_espece_dettes_fourn = _sum_by_mode(paiements_dette_fourn_jour, 'espece')
    total_sorties_espece = round(sorties_espece_achats + sorties_espece_dettes_fourn, 3)

    sorties_cheque = round(
        _sum_by_mode(paiements_achats_jour, 'cheque') + _sum_by_mode(paiements_dette_fourn_jour, 'cheque'), 3)
    sorties_virement = round(
        _sum_by_mode(paiements_achats_jour, 'virement') + _sum_by_mode(paiements_dette_fourn_jour, 'virement'), 3)
    total_sorties = round(total_sorties_espece + sorties_cheque + sorties_virement, 3)

    # Flux net du jour
    solde_espece = round(total_entrees_espece - total_sorties_espece, 3)
    solde_global = round(total_entrees - total_sorties, 3)

    # ===================================================================
    # SOLDE DE CLÔTURE = ouverture + mouvements du jour
    # ===================================================================
    cloture_espece   = round(ouv_espece + solde_espece, 3)
    cloture_cheque   = round(ouv_cheque + entrees_cheque - sorties_cheque, 3)
    cloture_virement = round(ouv_virement + entrees_virement - sorties_virement, 3)
    cloture_global   = round(cloture_espece + cloture_cheque + cloture_virement, 3)

    ca_jour = round(sum(v.total_ttc for v in ventes_jour), 3)
    marge_jour = round(sum(v.total_marge for v in ventes_jour), 3)

    return render_template('caisse_jour.html',
        jour=jour,
        aujourd_hui=aujourd_hui,
        jour_precedent=jour_precedent,
        jour_suivant=jour_suivant,
        peut_aller_demain=peut_aller_demain,
        ventes_jour=ventes_jour,
        achats_jour=achats_jour,
        ca_jour=ca_jour,
        marge_jour=marge_jour,
        # Ouverture
        ouv_espece=ouv_espece,
        ouv_cheque=ouv_cheque,
        ouv_virement=ouv_virement,
        ouv_global=ouv_global,
        # Entrées
        entrees_espece_ventes=entrees_espece_ventes,
        entrees_espece_dettes_clients=entrees_espece_dettes_clients,
        total_entrees_espece=total_entrees_espece,
        entrees_cheque=entrees_cheque,
        entrees_virement=entrees_virement,
        total_entrees=total_entrees,
        # Sorties
        sorties_espece_achats=sorties_espece_achats,
        sorties_espece_dettes_fourn=sorties_espece_dettes_fourn,
        total_sorties_espece=total_sorties_espece,
        sorties_cheque=sorties_cheque,
        sorties_virement=sorties_virement,
        total_sorties=total_sorties,
        # Flux du jour
        solde_espece=solde_espece,
        solde_global=solde_global,
        # Clôture
        cloture_espece=cloture_espece,
        cloture_cheque=cloture_cheque,
        cloture_virement=cloture_virement,
        cloture_global=cloture_global,
        # Détails paiements
        paiements_ventes_jour=paiements_ventes_jour,
        paiements_achats_jour=paiements_achats_jour,
        paiements_dette_client_jour=paiements_dette_client_jour,
        paiements_dette_fourn_jour=paiements_dette_fourn_jour,
    )


# ---------------------------------------------------------------------------
# Dettes
# ---------------------------------------------------------------------------

@app.route('/dettes')
@login_required
def dettes():
    """Tableau de bord des dettes clients et fournisseurs."""
    tous_clients = Client.query.order_by(Client.nom).all()
    tous_fournisseurs = Fournisseur.query.order_by(Fournisseur.nom).all()

    # Clients avec dettes
    clients_avec_dette = [c for c in tous_clients if c.total_du > 0]
    total_du_clients = round(sum(c.total_du for c in clients_avec_dette), 3)

    # Fournisseurs avec dettes
    fournisseurs_avec_dette = [f for f in tous_fournisseurs if f.total_du > 0]
    total_du_fournisseurs = round(sum(f.total_du for f in fournisseurs_avec_dette), 3)

    # Ventes impayées/partielles
    ventes_impayees = Vente.query.filter(
        Vente.statut_paiement.in_(['impaye', 'partiel'])
    ).order_by(Vente.date_vente.desc()).all()

    # Achats impayés/partiels
    achats_impaises = Achat.query.filter(
        Achat.statut_paiement.in_(['impaye', 'partiel'])
    ).order_by(Achat.date_achat.desc()).all()

    return render_template('dettes.html',
        clients_avec_dette=clients_avec_dette,
        fournisseurs_avec_dette=fournisseurs_avec_dette,
        total_du_clients=total_du_clients,
        total_du_fournisseurs=total_du_fournisseurs,
        ventes_impayees=ventes_impayees,
        achats_impaises=achats_impaises,
    )


# ---------------------------------------------------------------------------
# Paiements dette antérieure clients
# ---------------------------------------------------------------------------

@app.route('/clients/<int:id>/paiement_dette', methods=['POST'])
@login_required
def paiement_dette_client(id):
    """Enregistrer un versement du client sur sa dette antérieure."""
    client = Client.query.get_or_404(id)
    try:
        montant = round(float(request.form['montant']), 3)
        note = request.form.get('note', '').strip()
        if montant <= 0:
            flash('Le montant doit être supérieur à 0.', 'warning')
            return redirect(url_for('detail_client', id=id))
        if montant > client.dette_anterieure_restante:
            montant = client.dette_anterieure_restante
        mode_paiement = request.form.get('mode_paiement', 'espece').strip()
        p = PaiementDetteClient(
            client_id=client.id,
            montant=montant,
            mode_paiement=mode_paiement,
            note=note if note else None
        )
        db.session.add(p)
        db.session.commit()
        flash(f'Versement de {montant} DT enregistré sur la dette antérieure. Reste : {client.dette_anterieure_restante} DT', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erreur : {str(e)}', 'danger')
    return redirect(url_for('detail_client', id=id))


# ---------------------------------------------------------------------------
# Paiements dette antérieure fournisseurs
# ---------------------------------------------------------------------------

@app.route('/fournisseurs/<int:id>/paiement_dette', methods=['POST'])
@login_required
def paiement_dette_fournisseur(id):
    """Enregistrer un versement vers le fournisseur sur sa dette antérieure."""
    f = Fournisseur.query.get_or_404(id)
    try:
        montant = round(float(request.form['montant']), 3)
        note = request.form.get('note', '').strip()
        if montant <= 0:
            flash('Le montant doit être supérieur à 0.', 'warning')
            return redirect(url_for('detail_fournisseur', id=id))
        if montant > f.dette_anterieure_restante:
            montant = f.dette_anterieure_restante
        mode_paiement = request.form.get('mode_paiement', 'espece').strip()
        p = PaiementDetteFournisseur(
            fournisseur_id=f.id,
            montant=montant,
            mode_paiement=mode_paiement,
            note=note if note else None
        )
        db.session.add(p)
        db.session.commit()
        flash(f'Versement de {montant} DT enregistré sur la dette antérieure. Reste : {f.dette_anterieure_restante} DT', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erreur : {str(e)}', 'danger')
    return redirect(url_for('detail_fournisseur', id=id))


# ---------------------------------------------------------------------------
# Bilan mensuel
# ---------------------------------------------------------------------------

@app.route('/bilan')
@login_required
def bilan_list():
    """Liste de tous les bilans mensuels."""
    bilans = Bilan.query.order_by(Bilan.annee.desc(), Bilan.mois.desc()).all()
    return render_template('bilan_list.html', bilans=bilans)


@app.route('/bilan/nouveau', methods=['GET', 'POST'])
@app.route('/bilan/<int:id>/modifier', methods=['GET', 'POST'])
@login_required
def bilan_form(id=None):
    """Créer ou modifier un bilan mensuel."""
    bilan = Bilan.query.get_or_404(id) if id else None

    if request.method == 'POST':
        try:
            annee = int(request.form['annee'])
            mois = int(request.form['mois'])
            note = request.form.get('note', '').strip() or None

            # Vérifier unicite mois/année
            existing = Bilan.query.filter_by(annee=annee, mois=mois).first()
            if existing and (bilan is None or existing.id != bilan.id):
                flash('Un bilan existe déjà pour ce mois.', 'warning')
                return redirect(request.url)

            if bilan is None:
                bilan = Bilan(annee=annee, mois=mois, note=note)
                db.session.add(bilan)
                db.session.flush()
            else:
                bilan.annee = annee
                bilan.mois = mois
                bilan.note = note
                LigneBilan.query.filter_by(bilan_id=bilan.id).delete()

            # Lignes de charges
            libelles = request.form.getlist('libelle')
            montants = request.form.getlist('montant_ligne')
            categories = request.form.getlist('categorie')
            for lib, mont, cat in zip(libelles, montants, categories):
                lib = lib.strip()
                mont_s = mont.strip()
                if lib and mont_s:
                    ligne = LigneBilan(
                        bilan_id=bilan.id,
                        categorie=cat,
                        libelle=lib,
                        montant=round(float(mont_s), 3)
                    )
                    db.session.add(ligne)

            db.session.commit()
            flash(f'Bilan {bilan.label_mois} enregistré.', 'success')
            return redirect(url_for('bilan_detail', id=bilan.id))
        except Exception as e:
            db.session.rollback()
            flash(f'Erreur : {str(e)}', 'danger')

    # Calcul bénéfice brut de la période si on est en création
    now = datetime.now()
    defaut_annee = bilan.annee if bilan else now.year
    defaut_mois = bilan.mois if bilan else now.month
    return render_template('bilan_form.html', bilan=bilan,
                           defaut_annee=defaut_annee, defaut_mois=defaut_mois)


@app.route('/bilan/<int:id>')
@login_required
def bilan_detail(id):
    """Détail d'un bilan mensuel avec calcul du bénéfice net."""
    bilan = Bilan.query.get_or_404(id)

    # Bénéfice brut = total des ventes du mois
    ventes_mois = Vente.query.filter(
        extract('year', Vente.date_vente) == bilan.annee,
        extract('month', Vente.date_vente) == bilan.mois
    ).all()
    benefice_brut = round(sum(v.total_marge for v in ventes_mois), 3)
    ca_mois = round(sum(v.total_ttc for v in ventes_mois), 3)

    total_charges = bilan.total_charges
    benefice_net = round(benefice_brut - total_charges, 3)
    disponible = round(benefice_net - bilan.pris_en_poche, 3)

    # Grouper charges par catégorie
    charges_par_cat = defaultdict(list)
    for l in bilan.lignes:
        charges_par_cat[l.categorie].append(l)

    return render_template('bilan_detail.html',
        bilan=bilan,
        ventes_mois=ventes_mois,
        ca_mois=ca_mois,
        benefice_brut=benefice_brut,
        total_charges=total_charges,
        benefice_net=benefice_net,
        disponible=disponible,
        charges_par_cat=dict(charges_par_cat)
    )


@app.route('/bilan/<int:id>/prise_en_poche', methods=['POST'])
@login_required
def bilan_prise_en_poche(id):
    """Enregistrer une prise de bénéfice en poche."""
    bilan = Bilan.query.get_or_404(id)
    try:
        montant = round(float(request.form['montant']), 3)
        if montant <= 0:
            flash('Montant invalide.', 'warning')
            return redirect(url_for('bilan_detail', id=id))
        bilan.pris_en_poche = round(bilan.pris_en_poche + montant, 3)
        db.session.commit()
        flash(f'{montant} DT pris en poche. Total retitré : {bilan.pris_en_poche} DT', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erreur : {str(e)}', 'danger')
    return redirect(url_for('bilan_detail', id=id))


@app.route('/bilan/<int:id>/supprimer', methods=['POST'])
@login_required
def supprimer_bilan(id):
    bilan = Bilan.query.get_or_404(id)
    try:
        db.session.delete(bilan)
        db.session.commit()
        flash('Bilan supprimé.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erreur : {str(e)}', 'danger')
    return redirect(url_for('bilan_list'))


# ---------------------------------------------------------------------------
# Export CSV
# ---------------------------------------------------------------------------

@app.route('/export/ventes')
@login_required
def export_ventes_csv():
    """Export de l'historique des ventes en fichier CSV."""
    ventes = Vente.query.order_by(Vente.date_vente.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output, delimiter=';')

    # En-tête
    writer.writerow(['ID Vente', 'Date', 'Opérateur', 'Valeur (DT)', 'Quantité',
                     'Prix Vente Unitaire', 'Total Ligne', 'Marge Ligne',
                     'Total Vente', 'Marge Vente'])

    for vente in ventes:
        for ligne in vente.lignes:
            writer.writerow([
                vente.id,
                vente.date_vente.strftime('%d/%m/%Y %H:%M'),
                ligne.produit.operateur if ligne.produit else 'N/A',
                ligne.produit.valeur if ligne.produit else 'N/A',
                ligne.quantite,
                ligne.prix_vente_unitaire,
                ligne.total_ligne,
                ligne.marge_ligne,
                vente.total_ttc,
                vente.total_marge
            ])

    output.seek(0)
    filename = f"ventes_{date.today().strftime('%Y%m%d')}.csv"
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename={filename}'}
    )


@app.route('/export/achats')
@login_required
def export_achats_csv():
    """Export de l'historique des achats en fichier CSV."""
    tous_achats = Achat.query.options(
        joinedload(Achat.produit), joinedload(Achat.fournisseur)
    ).order_by(Achat.date_achat.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output, delimiter=';')

    writer.writerow(['ID Achat', 'Date', 'Opérateur', 'Valeur (DT)', 'Quantité',
                     'Prix Achat Unitaire', 'Total Achat', 'Fournisseur',
                     'Statut Paiement', 'Montant Payé', 'Mode Paiement'])

    for a in tous_achats:
        writer.writerow([
            a.id,
            a.date_achat.strftime('%d/%m/%Y %H:%M'),
            a.produit.operateur if a.produit else 'N/A',
            a.produit.valeur if a.produit else 'N/A',
            a.quantite,
            a.prix_achat_unitaire,
            a.total_achat,
            a.fournisseur.nom if a.fournisseur else '—',
            a.statut_paiement,
            a.montant_paye,
            a.mode_paiement,
        ])

    output.seek(0)
    filename = f"achats_{date.today().strftime('%Y%m%d')}.csv"
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename={filename}'}
    )


# ---------------------------------------------------------------------------
# Error handlers
# ---------------------------------------------------------------------------

@app.errorhandler(404)
def page_not_found(e):
    return render_template('404.html'), 404


@app.errorhandler(500)
def internal_error(e):
    db.session.rollback()
    return render_template('500.html'), 500


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    app.run(debug=False, host='127.0.0.1', port=5000)
