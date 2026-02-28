"""
models.py - Définition des modèles SQLAlchemy pour la base de données SQLite
Tables : Produit, Vente, LigneVente, Achat, Client, Fournisseur,
         PrixClientProduit, PrixFournisseurProduit, PaiementVente, PaiementAchat,
         PaiementDetteClient, PaiementDetteFournisseur, Bilan, LigneBilan
"""

from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()


class Client(db.Model):
    """Représente un client avec ses prix personnalisés par produit."""
    __tablename__ = 'client'

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(100), nullable=False)
    telephone = db.Column(db.String(30), nullable=True)
    note = db.Column(db.String(200), nullable=True)
    dette_anterieure = db.Column(db.Float, nullable=False, default=0.0)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    # Relations
    prix_produits = db.relationship('PrixClientProduit', backref='client',
                                    lazy=True, cascade='all, delete-orphan')
    ventes = db.relationship('Vente', backref='client', lazy=True)

    # Relations paiements dette antérieure
    paiements_dette = db.relationship('PaiementDetteClient', backref='client',
                                      lazy=True, cascade='all, delete-orphan')

    @property
    def dette_anterieure_restante(self):
        """Solde restant de la dette antérieure après versements."""
        paye = sum(p.montant for p in self.paiements_dette)
        return round(max(self.dette_anterieure - paye, 0.0), 3)

    @property
    def total_du(self):
        """Somme de tous les restes à payer sur les ventes + dette antérieure restante."""
        return round(sum(v.reste_a_payer for v in self.ventes) + self.dette_anterieure_restante, 3)

    def __repr__(self):
        return f'<Client {self.nom}>'


class PrixClientProduit(db.Model):
    """Prix de vente spécifique d'un produit pour un client donné."""
    __tablename__ = 'prix_client_produit'

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('client.id'), nullable=False)
    produit_id = db.Column(db.Integer, db.ForeignKey('produit.id'), nullable=False)
    prix_vente = db.Column(db.Float, nullable=False)

    produit = db.relationship('Produit', lazy=True)

    def __repr__(self):
        return f'<PrixClientProduit client={self.client_id} produit={self.produit_id}>'


class Fournisseur(db.Model):
    """Représente un fournisseur avec ses prix d'achat par produit."""
    __tablename__ = 'fournisseur'

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(100), nullable=False)
    telephone = db.Column(db.String(30), nullable=True)
    note = db.Column(db.String(200), nullable=True)
    dette_anterieure = db.Column(db.Float, nullable=False, default=0.0)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    # Relations
    prix_produits = db.relationship('PrixFournisseurProduit', backref='fournisseur',
                                    lazy=True, cascade='all, delete-orphan')
    achats = db.relationship('Achat', backref='fournisseur', lazy=True)
    paiements_dette = db.relationship('PaiementDetteFournisseur', backref='fournisseur',
                                      lazy=True, cascade='all, delete-orphan')

    @property
    def dette_anterieure_restante(self):
        """Solde restant de la dette antérieure après versements."""
        paye = sum(p.montant for p in self.paiements_dette)
        return round(max(self.dette_anterieure - paye, 0.0), 3)

    @property
    def total_du(self):
        """Somme des achats non soldés + dette antérieure restante."""
        return round(sum(a.reste_a_payer for a in self.achats) + self.dette_anterieure_restante, 3)

    def __repr__(self):
        return f'<Fournisseur {self.nom}>'


class PrixFournisseurProduit(db.Model):
    """Prix d'achat spécifique d'un produit pour un fournisseur donné."""
    __tablename__ = 'prix_fournisseur_produit'

    id = db.Column(db.Integer, primary_key=True)
    fournisseur_id = db.Column(db.Integer, db.ForeignKey('fournisseur.id'), nullable=False)
    produit_id = db.Column(db.Integer, db.ForeignKey('produit.id'), nullable=False)
    prix_achat = db.Column(db.Float, nullable=False)

    produit = db.relationship('Produit', lazy=True)

    def __repr__(self):
        return f'<PrixFournisseurProduit fournisseur={self.fournisseur_id} produit={self.produit_id}>'


class Produit(db.Model):
    """Représente une carte de recharge (opérateur + valeur)."""
    __tablename__ = 'produit'

    id = db.Column(db.Integer, primary_key=True)
    operateur = db.Column(db.String(50), nullable=False)       # Orange, Ooredoo, TT
    valeur = db.Column(db.Float, nullable=False)               # 5, 10, 20, ...
    prix_achat = db.Column(db.Float, nullable=False)           # Prix d'achat catalogue
    prix_vente = db.Column(db.Float, nullable=False)           # Prix de vente catalogue
    stock = db.Column(db.Integer, nullable=False, default=0)   # Quantité en stock

    # Relations
    lignes_vente = db.relationship('LigneVente', backref='produit', lazy=True)
    achats = db.relationship('Achat', backref='produit', lazy=True)

    def __repr__(self):
        return f'<Produit {self.operateur} {self.valeur}DT>'

    def to_dict(self):
        return {
            'id': self.id,
            'operateur': self.operateur,
            'valeur': self.valeur,
            'prix_achat': self.prix_achat,
            'prix_vente': self.prix_vente,
            'stock': self.stock,
            'marge': round(self.prix_vente - self.prix_achat, 3)
        }


class Vente(db.Model):
    """Représente une transaction de vente (peut contenir plusieurs lignes)."""
    __tablename__ = 'vente'

    id = db.Column(db.Integer, primary_key=True)
    date_vente = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    total_ttc = db.Column(db.Float, nullable=False, default=0.0)
    total_marge = db.Column(db.Float, nullable=False, default=0.0)

    # Client (optionnel — vente anonyme possible)
    client_id = db.Column(db.Integer, db.ForeignKey('client.id'), nullable=True)

    # Paiement
    montant_paye = db.Column(db.Float, nullable=False, default=0.0)  # Ce qui a été payé
    statut_paiement = db.Column(db.String(20), nullable=False, default='complet')
    mode_paiement = db.Column(db.String(20), nullable=False, default='espece')
    # statut: 'complet' | 'partiel' | 'impaye'
    # mode: 'espece' | 'cheque' | 'virement'

    @property
    def reste_a_payer(self):
        return round(max(self.total_ttc - self.montant_paye, 0.0), 3)

    # Relations
    lignes = db.relationship('LigneVente', backref='vente', lazy=True, cascade='all, delete-orphan')
    paiements = db.relationship('PaiementVente', backref='vente', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f'<Vente #{self.id} {self.date_vente}>'


class PaiementVente(db.Model):
    """Enregistre chaque versement reçu pour une vente (paiements partiels successifs)."""
    __tablename__ = 'paiement_vente'

    id = db.Column(db.Integer, primary_key=True)
    vente_id = db.Column(db.Integer, db.ForeignKey('vente.id'), nullable=False)
    date_paiement = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    montant = db.Column(db.Float, nullable=False)
    mode_paiement = db.Column(db.String(20), nullable=False, default='espece')
    note = db.Column(db.String(200), nullable=True)

    def __repr__(self):
        return f'<PaiementVente vente={self.vente_id} montant={self.montant}>'


class LigneVente(db.Model):
    """Représente une ligne dans une vente (1 produit × quantité)."""
    __tablename__ = 'ligne_vente'

    id = db.Column(db.Integer, primary_key=True)
    vente_id = db.Column(db.Integer, db.ForeignKey('vente.id'), nullable=False)
    produit_id = db.Column(db.Integer, db.ForeignKey('produit.id'), nullable=False)
    quantite = db.Column(db.Integer, nullable=False)
    prix_vente_unitaire = db.Column(db.Float, nullable=False)
    prix_achat_unitaire = db.Column(db.Float, nullable=False)
    total_ligne = db.Column(db.Float, nullable=False)
    marge_ligne = db.Column(db.Float, nullable=False)

    def __repr__(self):
        return f'<LigneVente vente={self.vente_id} produit={self.produit_id}>'


class Achat(db.Model):
    """Représente une entrée de stock (achat de cartes auprès d'un fournisseur)."""
    __tablename__ = 'achat'

    id = db.Column(db.Integer, primary_key=True)
    produit_id = db.Column(db.Integer, db.ForeignKey('produit.id'), nullable=False)
    fournisseur_id = db.Column(db.Integer, db.ForeignKey('fournisseur.id'), nullable=True)
    date_achat = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    quantite = db.Column(db.Integer, nullable=False)
    prix_achat_unitaire = db.Column(db.Float, nullable=False)
    total_achat = db.Column(db.Float, nullable=False)
    note = db.Column(db.String(200), nullable=True)

    # Paiement fournisseur
    montant_paye = db.Column(db.Float, nullable=False, default=0.0)
    statut_paiement = db.Column(db.String(20), nullable=False, default='complet')
    mode_paiement = db.Column(db.String(20), nullable=False, default='espece')
    # statut: 'complet' | 'partiel' | 'impaye'
    # mode: 'espece' | 'cheque' | 'virement'

    @property
    def reste_a_payer(self):
        return round(max(self.total_achat - self.montant_paye, 0.0), 3)

    # Relations
    paiements = db.relationship('PaiementAchat', backref='achat', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f'<Achat #{self.id} produit={self.produit_id}>'


class PaiementAchat(db.Model):
    """Enregistre chaque versement effectué pour un achat (règlements fournisseur)."""
    __tablename__ = 'paiement_achat'

    id = db.Column(db.Integer, primary_key=True)
    achat_id = db.Column(db.Integer, db.ForeignKey('achat.id'), nullable=False)
    date_paiement = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    montant = db.Column(db.Float, nullable=False)
    mode_paiement = db.Column(db.String(20), nullable=False, default='espece')
    note = db.Column(db.String(200), nullable=True)

    def __repr__(self):
        return f'<PaiementAchat achat={self.achat_id} montant={self.montant}>'


class PaiementDetteClient(db.Model):
    """Versement d'un client sur sa dette antérieure."""
    __tablename__ = 'paiement_dette_client'

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('client.id'), nullable=False)
    date_paiement = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    montant = db.Column(db.Float, nullable=False)
    mode_paiement = db.Column(db.String(20), nullable=False, default='espece')
    note = db.Column(db.String(200), nullable=True)

    def __repr__(self):
        return f'<PaiementDetteClient client={self.client_id} montant={self.montant}>'


class PaiementDetteFournisseur(db.Model):
    """Versement effectué à un fournisseur sur sa dette antérieure."""
    __tablename__ = 'paiement_dette_fournisseur'

    id = db.Column(db.Integer, primary_key=True)
    fournisseur_id = db.Column(db.Integer, db.ForeignKey('fournisseur.id'), nullable=False)
    date_paiement = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    montant = db.Column(db.Float, nullable=False)
    mode_paiement = db.Column(db.String(20), nullable=False, default='espece')
    note = db.Column(db.String(200), nullable=True)

    def __repr__(self):
        return f'<PaiementDetteFournisseur fournisseur={self.fournisseur_id} montant={self.montant}>'


class Bilan(db.Model):
    """Bilan mensuel : charges, salaires, prêts, bénéfice net, prise en poche."""
    __tablename__ = 'bilan'

    id = db.Column(db.Integer, primary_key=True)
    annee = db.Column(db.Integer, nullable=False)
    mois = db.Column(db.Integer, nullable=False)       # 1-12
    note = db.Column(db.String(300), nullable=True)
    cloture = db.Column(db.Boolean, nullable=False, default=False)
    pris_en_poche = db.Column(db.Float, nullable=False, default=0.0)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    lignes = db.relationship('LigneBilan', backref='bilan', lazy=True, cascade='all, delete-orphan')

    @property
    def total_charges(self):
        return round(sum(l.montant for l in self.lignes), 3)

    @property
    def label_mois(self):
        mois_noms = ['', 'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
                     'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre']
        return f"{mois_noms[self.mois]} {self.annee}"

    def __repr__(self):
        return f'<Bilan {self.annee}/{self.mois}>'


class LigneBilan(db.Model):
    """Ligne de charge dans un bilan mensuel (charge fixe, salaire, prêt, autre)."""
    __tablename__ = 'ligne_bilan'

    id = db.Column(db.Integer, primary_key=True)
    bilan_id = db.Column(db.Integer, db.ForeignKey('bilan.id'), nullable=False)
    categorie = db.Column(db.String(30), nullable=False)
    # 'charge_fixe' | 'salaire' | 'pret' | 'autre'
    libelle = db.Column(db.String(150), nullable=False)
    montant = db.Column(db.Float, nullable=False)

    def __repr__(self):
        return f'<LigneBilan {self.categorie} {self.libelle} {self.montant}DT>'


class ConfigInitiale(db.Model):
    """Configuration initiale de l'application : soldes de départ et investissements.
    Note: Les dettes clients/fournisseurs sont gérées individuellement via le champ dette_anterieure."""
    __tablename__ = 'config_initiale'

    id = db.Column(db.Integer, primary_key=True)
    date_config = db.Column(db.Date, nullable=False)
    
    # Soldes initiaux par mode de paiement
    solde_espece_initial = db.Column(db.Float, default=0.0)
    solde_cheque_initial = db.Column(db.Float, default=0.0)
    solde_banque_initial = db.Column(db.Float, default=0.0)
    
    # Investissements personnels ou apports de capital
    investissement_initial = db.Column(db.Float, default=0.0)
    notes = db.Column(db.Text, nullable=True)

    def __repr__(self):
        return f'<ConfigInitiale {self.date_config}>'
