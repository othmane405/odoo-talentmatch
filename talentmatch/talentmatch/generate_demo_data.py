#!/usr/bin/env python3
"""Create a fictional TalentMatch demo through the local Odoo service API."""

import argparse
import base64
import getpass
import hashlib
import html
import json
import logging
import os
import re
import sys
import time
import xmlrpc.client
from pathlib import Path

from PyPDF2 import PdfReader
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)


ODOO_URL = "http://127.0.0.1:8069"
DATABASE = "TalentMatchInstallTest_20261106"
DEMO_MARKER = "TALENTMATCH-DEMO-V1"
TECHNICAL_TYPE = "TalentMatch Demo Technical v1"
BOOTSTRAP_TECHNICAL_SKILL = "Data Preparation"
OUTPUT_DIR = Path(__file__).resolve().parent / "demo_cvs"
LOG_PATH = Path(__file__).resolve().parent / "demo_generation.log"


JOBS = {
    "data_scientist": {
        "name": "Data Scientist Intern",
        "description": (
            "<p><strong>Mission</strong></p>"
            "<p>Contribuer à des travaux de modélisation et d'analyse "
            "statistique sur des jeux de données métier. L'équipe accompagne "
            "des projets exploratoires, de la préparation des données à la "
            "communication des résultats.</p>"
            "<p><strong>Responsabilités</strong></p><ul>"
            "<li>Préparer, contrôler et documenter des données.</li>"
            "<li>Réaliser des analyses exploratoires et des expériences "
            "de machine learning encadrées.</li>"
            "<li>Présenter les limites et résultats de façon reproductible.</li>"
            "</ul><p><strong>Profil</strong> Étudiant ou jeune diplômé en "
            "statistique, mathématiques appliquées ou science des données. "
            "Dossier de démonstration : offres et candidatures fictives.</p>"
        ),
        "skills": [
            "Python", "Statistics", "Pandas", "NumPy", "SQL",
            "Machine Learning", "Data Visualization", "Problem-Solving",
            "Critical Thinking", "Communication",
        ],
    },
    "data_analyst": {
        "name": "Data Analyst Intern",
        "description": (
            "<p><strong>Mission</strong></p>"
            "<p>Transformer des données opérationnelles en indicateurs "
            "fiables et en analyses compréhensibles pour les équipes "
            "produit et métier.</p><p><strong>Responsabilités</strong></p>"
            "<ul><li>Extraire et vérifier des données avec SQL.</li>"
            "<li>Réaliser des préparations, analyses descriptives et "
            "visualisations.</li><li>Documenter les hypothèses et partager "
            "les résultats avec les parties prenantes.</li></ul>"
            "<p><strong>Profil</strong> Formation en analytique, économie, "
            "statistique ou informatique. Dossier de démonstration : offres "
            "et candidatures fictives.</p>"
        ),
        "skills": [
            "SQL", "Python", "Pandas", "Data Visualization", "Statistics",
            "Data Preparation", "Communication", "Teamwork", "Organizational",
            "Decision-Making",
        ],
    },
    "ml_engineer": {
        "name": "Machine Learning Engineer Intern",
        "description": (
            "<p><strong>Mission</strong></p>"
            "<p>Participer au développement de prototypes de machine "
            "learning et améliorer leur qualité logicielle et leur "
            "reproductibilité.</p><p><strong>Responsabilités</strong></p>"
            "<ul><li>Préparer des jeux de données et entraîner des modèles "
            "encadrés.</li><li>Comparer des résultats avec des métriques "
            "appropriées.</li><li>Versionner le code et collaborer avec "
            "l'équipe d'ingénierie.</li></ul>"
            "<p><strong>Profil</strong> Étudiant en informatique, IA ou "
            "mathématiques appliquées. Dossier de démonstration : offres "
            "et candidatures fictives.</p>"
        ),
        "skills": [
            "Python", "Machine Learning", "Scikit-learn", "PyTorch",
            "TensorFlow", "Git", "SQL", "Problem-Solving", "Critical Thinking",
            "Teamwork",
        ],
    },
    "nlp_engineer": {
        "name": "NLP & Generative AI Engineer Intern",
        "description": (
            "<p><strong>Mission</strong></p>"
            "<p>Explorer des méthodes de traitement automatique du langage "
            "et des applications génératives en privilégiant l'évaluation, "
            "la traçabilité et la sécurité des résultats.</p>"
            "<p><strong>Responsabilités</strong></p><ul>"
            "<li>Préparer des corpus et prototyper des pipelines NLP.</li>"
            "<li>Évaluer des modèles et documenter leurs limites.</li>"
            "<li>Construire des démonstrateurs Python reproductibles en "
            "équipe.</li></ul><p><strong>Profil</strong> Étudiant en IA, "
            "informatique ou linguistique computationnelle. Dossier de "
            "démonstration : offres et candidatures fictives.</p>"
        ),
        "skills": [
            "Python", "NLP", "Transformers", "Generative AI",
            "Prompt Engineering", "PyTorch", "Git", "Data Preparation",
            "Communication", "Teamwork",
        ],
    },
}


CANDIDATES = [
    {
        "id": "TM-DEMO-01", "job": "data_scientist",
        "name": "Lina Benyoussef", "phone": "+1 202 555 0101",
        "email": "tm-demo-01@example.invalid",
        "city": "Lyon, France", "level": "Excellent",
        "headline": "Étudiante en science des données, orientée expérimentation "
                    "statistique et modèles interprétables.",
        "education": "Master 1 Science des données — Institut Numérique "
                     "Atlantique (établissement fictif), 2025–2027.",
        "experience": [
            "Stage de 5 mois au Laboratoire Data Atelier (organisation fictive) : "
            "nettoyage et préparation de données de ventes avec Python et Pandas. "
            "J'ai comparé les distributions avant et après traitement, consigné "
            "les valeurs manquantes et partagé les contrôles avec l'équipe.",
            "Projet tutoré : requêtes SQL pour réunir trois tables, analyse "
            "statistique avec NumPy et Pandas, puis visualisation des tendances. "
            "J'ai présenté les hypothèses et limites à un groupe pluridisciplinaire.",
        ],
        "projects": [
            "Régression de référence avec Scikit-learn : séparation des jeux "
            "d'entraînement et de validation, comparaison de métriques et "
            "documentation des erreurs.",
            "Notebook reproductible d'analyse exploratoire, versionné avec Git "
            "et relu par deux camarades.",
        ],
        "technical": ["Python", "SQL", "Pandas", "NumPy", "Statistics",
                      "Machine Learning", "Data Visualization", "Scikit-learn", "Git"],
        "soft": ["Critical Thinking", "Problem-Solving", "Communication",
                 "Teamwork", "Organizational"],
        "languages": "Français courant, anglais professionnel.",
    },
    {
        "id": "TM-DEMO-02", "job": "data_scientist",
        "name": "Adam Lefèvre", "phone": "+1 202 555 0102",
        "email": "tm-demo-02@example.invalid",
        "city": "Nantes, France", "level": "Intermédiaire",
        "headline": "Étudiant en mathématiques appliquées, premières expériences "
                    "en analyse de données et programmation.",
        "education": "Licence Mathématiques appliquées — Université des Rives "
                     "(établissement fictif), 2023–2026.",
        "experience": [
            "Projet académique de statistiques descriptives : j'ai nettoyé un "
            "petit fichier tabulaire avec Python et Pandas, puis calculé des "
            "moyennes et quantiles. Le travail a été réalisé en binôme.",
            "Initiation à SQL pour filtrer et agréger des données pendant un "
            "atelier universitaire. Je sais écrire des requêtes simples mais "
            "n'ai pas encore administré de base de production.",
        ],
        "projects": [
            "J'ai testé une régression linéaire pédagogique et comparé ses "
            "prédictions à une moyenne de référence ; la validation est restée "
            "limitée à un jeu de cours.",
            "Compte rendu de projet avec graphiques simples et limites de "
            "l'échantillon présentées à l'enseignant.",
        ],
        "technical": ["Python", "Pandas", "Statistics", "SQL", "Data Visualization"],
        "soft": ["Teamwork", "Communication", "Critical Thinking"],
        "languages": "Français courant, anglais intermédiaire.",
    },
    {
        "id": "TM-DEMO-03", "job": "data_scientist",
        "name": "Nour El Fassi", "phone": "+1 202 555 0103",
        "email": "tm-demo-03@example.invalid",
        "city": "Rennes, France", "level": "Adéquation faible",
        "headline": "Étudiante en gestion, en reconversion exploratoire vers "
                    "les métiers de la donnée.",
        "education": "Licence Gestion des organisations — Campus des Horizons "
                     "(établissement fictif), 2023–2026.",
        "experience": [
            "Assistante administrative dans une association fictive : mise à "
            "jour de tableaux de suivi et préparation de comptes rendus. "
            "Les analyses étaient réalisées à partir de modèles existants.",
            "J'ai suivi une courte initiation à la programmation et souhaite "
            "approfondir Python ; je n'ai pas encore construit de modèle "
            "de machine learning.",
        ],
        "projects": [
            "Travail de cours sur la présentation d'indicateurs mensuels dans "
            "un tableur. Aucun traitement statistique avancé n'a été réalisé.",
            "Je connais de nom les bibliothèques de données, sans expérience "
            "pratique de NumPy ou Scikit-learn.",
        ],
        "technical": ["Excel", "SQL"],
        "soft": ["Communication", "Adaptability", "Organizational"],
        "languages": "Français courant, anglais scolaire.",
    },
    {
        "id": "TM-DEMO-04", "job": "data_analyst",
        "name": "Inès Martin", "phone": "+1 202 555 0104",
        "email": "tm-demo-04@example.invalid",
        "city": "Lille, France", "level": "Excellent",
        "headline": "Étudiante en économétrie, à l'aise avec l'extraction, "
                    "la préparation et la restitution de données.",
        "education": "Master Économie quantitative — Institut des Passerelles "
                     "(établissement fictif), 2025–2027.",
        "experience": [
            "Stage de 4 mois chez Observatoire des Usages (organisation fictive) : "
            "requêtes SQL pour assembler des données d'activité, vérification "
            "des doublons et documentation des règles de préparation.",
            "J'ai construit des tableaux de bord exploratoires avec Python et "
            "Pandas, puis présenté les tendances et les réserves de qualité "
            "aux équipes produit et métier.",
        ],
        "projects": [
            "Analyse d'indicateurs de fréquentation : calculs statistiques, "
            "visualisations comparatives et contrôle des définitions métier.",
            "Projet d'équipe livré avant l'échéance ; j'ai coordonné la revue "
            "des requêtes et consigné les décisions.",
        ],
        "technical": ["SQL", "Python", "Pandas", "Data Visualization",
                      "Statistics", "Data Preparation", "Excel"],
        "soft": ["Communication", "Teamwork", "Organizational",
                 "Decision-Making", "Time Management"],
        "languages": "Français courant, anglais professionnel.",
    },
    {
        "id": "TM-DEMO-05", "job": "data_analyst",
        "name": "Sami Haddad", "phone": "+1 202 555 0105",
        "email": "tm-demo-05@example.invalid",
        "city": "Montpellier, France", "level": "Intermédiaire",
        "headline": "Étudiant en économie, avec une expérience de cours en "
                    "requêtes et visualisation.",
        "education": "Licence Économie et gestion — École des Terrasses "
                     "(établissement fictif), 2023–2026.",
        "experience": [
            "Dans un projet de cours, j'ai utilisé SQL pour filtrer un jeu de "
            "données et calculer des totaux. Les requêtes ont été revues par "
            "l'enseignant avant leur présentation.",
            "J'ai préparé des graphiques dans un tableur et commencé à utiliser "
            "Pandas pour corriger des valeurs manquantes sur un échantillon.",
        ],
        "projects": [
            "Comparaison descriptive de deux périodes avec moyenne et médiane ; "
            "les conclusions restent limitées à l'échantillon étudié.",
            "Travail collaboratif de quatre personnes, avec restitution orale "
            "des choix de présentation.",
        ],
        "technical": ["SQL", "Pandas", "Excel", "Data Visualization", "Statistics"],
        "soft": ["Teamwork", "Communication", "Adaptability"],
        "languages": "Français courant, anglais intermédiaire.",
    },
    {
        "id": "TM-DEMO-06", "job": "data_analyst",
        "name": "Yasmine Rami", "phone": "+1 202 555 0106",
        "email": "tm-demo-06@example.invalid",
        "city": "Dijon, France", "level": "Adéquation faible",
        "headline": "Assistante de gestion souhaitant découvrir l'analyse "
                    "de données.",
        "education": "BTS Gestion administrative — Centre des Horizons "
                     "(établissement fictif), 2024–2026.",
        "experience": [
            "Suivi de dossiers et mise à jour régulière de tableaux Excel "
            "existants. J'ai vérifié quelques totaux avant transmission, "
            "sans écrire de requêtes SQL.",
            "Je souhaite apprendre Python et la visualisation de données ; "
            "je n'ai pas encore réalisé d'analyse avec ces outils.",
        ],
        "projects": [
            "Création d'un tableau de suivi de tâches à partir d'un modèle "
            "fourni. Les indicateurs et formules étaient déjà définis.",
            "Participation à des réunions d'équipe et rédaction de synthèses "
            "courtes pour les utilisateurs.",
        ],
        "technical": ["Excel"],
        "soft": ["Communication", "Teamwork"],
        "languages": "Français courant.",
    },
    {
        "id": "TM-DEMO-07", "job": "ml_engineer",
        "name": "Amir Belkacem", "phone": "+1 202 555 0107",
        "email": "tm-demo-07@example.invalid",
        "city": "Grenoble, France", "level": "Excellent",
        "headline": "Étudiant en informatique, intéressé par des pipelines "
                    "de modèles testables et reproductibles.",
        "education": "Master 1 Intelligence artificielle — Institut des "
                     "Monts (établissement fictif), 2025–2027.",
        "experience": [
            "Stage de 5 mois dans l'équipe fictive Atelier Modèles : préparation "
            "de données avec Python et SQL, entraînement de modèles Scikit-learn "
            "et comparaison de résultats sur un jeu de validation séparé.",
            "J'ai analysé les erreurs, documenté les limites et demandé une revue "
            "de code avant intégration des changements.",
        ],
        "projects": [
            "Prototype PyTorch de classification : préparation de lots, suivi "
            "des métriques et comparaison à une baseline simple.",
            "Code et instructions d'exécution versionnés avec Git ; travail "
            "mené en équipe avec revue hebdomadaire.",
        ],
        "technical": ["Python", "Machine Learning", "Scikit-learn", "PyTorch",
                      "SQL", "Git", "Data Preparation"],
        "soft": ["Problem-Solving", "Critical Thinking", "Teamwork",
                 "Communication"],
        "languages": "Français courant, anglais professionnel.",
    },
    {
        "id": "TM-DEMO-08", "job": "ml_engineer",
        "name": "Clara Dubois", "phone": "+1 202 555 0108",
        "email": "tm-demo-08@example.invalid",
        "city": "Tours, France", "level": "Intermédiaire",
        "headline": "Étudiante en génie logiciel, avec des projets de cours "
                    "en Python et apprentissage supervisé.",
        "education": "Licence Informatique — Université des Lisières "
                     "(établissement fictif), 2023–2026.",
        "experience": [
            "Projet universitaire : préparation d'un jeu de données et "
            "entraînement d'un classifieur Scikit-learn. J'ai comparé précision "
            "et rappel, sans déploiement en production.",
            "Utilisation de Git pour gérer des branches et corriger des tests "
            "simples avec une autre étudiante.",
        ],
        "projects": [
            "Exercice PyTorch guidé pour entraîner un petit réseau ; j'ai suivi "
            "le tutoriel et modifié quelques paramètres.",
            "Requêtes SQL de base et scripts Python pour préparer des données "
            "d'exercice.",
        ],
        "technical": ["Python", "Scikit-learn", "Machine Learning", "Git", "SQL"],
        "soft": ["Teamwork", "Adaptability", "Problem-Solving"],
        "languages": "Français courant, anglais intermédiaire.",
    },
    {
        "id": "TM-DEMO-09", "job": "ml_engineer",
        "name": "Hicham Saïdi", "phone": "+1 202 555 0109",
        "email": "tm-demo-09@example.invalid",
        "city": "Angers, France", "level": "Adéquation faible",
        "headline": "Étudiant en réseaux, motivé par une première expérience "
                    "en intelligence artificielle.",
        "education": "Licence Systèmes et réseaux — Campus des Rives "
                     "(établissement fictif), 2023–2026.",
        "experience": [
            "Projet de scripts d'administration en Python pour automatiser "
            "des contrôles de fichiers. Le travail ne comportait pas "
            "d'entraînement de modèle.",
            "J'ai participé à des séances de découverte du machine learning "
            "et connais quelques notions, mais n'ai pas encore mené "
            "d'évaluation expérimentale.",
        ],
        "projects": [
            "Configuration de dépôts Git pour un projet de réseau en groupe.",
            "J'ai lu des présentations sur TensorFlow sans réaliser de modèle "
            "avec cette bibliothèque.",
        ],
        "technical": ["Python", "Git", "TensorFlow"],
        "soft": ["Teamwork", "Adaptability"],
        "languages": "Français courant, anglais scolaire.",
    },
    {
        "id": "TM-DEMO-10", "job": "nlp_engineer",
        "name": "Salma Benali", "phone": "+1 202 555 0110",
        "email": "tm-demo-10@example.invalid",
        "city": "Paris, France", "level": "Excellent",
        "headline": "Étudiante en linguistique computationnelle, centrée sur "
                    "l'évaluation et la traçabilité des systèmes de langage.",
        "education": "Master Traitement automatique des langues — Institut "
                     "des Langues Numériques (établissement fictif), 2025–2027.",
        "experience": [
            "Stage de 4 mois au laboratoire fictif Langage & Données : préparation "
            "de corpus avec Python, analyse des erreurs et comparaison de "
            "pipelines NLP sur des exemples documentés.",
            "J'ai construit un prototype utilisant des Transformers avec PyTorch, "
            "mesuré ses limites et présenté les résultats à une équipe "
            "pluridisciplinaire.",
        ],
        "projects": [
            "Démonstrateur de génération de résumés : prompts versionnés, "
            "jeu d'évaluation relu manuellement et journal des erreurs.",
            "Code partagé via Git ; j'ai organisé les retours de revue et "
            "documenté les cas où le modèle manque de sources.",
        ],
        "technical": ["Python", "NLP", "Transformers", "Generative AI",
                      "Prompt Engineering", "PyTorch", "Git", "Data Preparation"],
        "soft": ["Communication", "Teamwork", "Critical Thinking",
                 "Problem-Solving"],
        "languages": "Français courant, anglais professionnel, arabe courant.",
    },
    {
        "id": "TM-DEMO-11", "job": "nlp_engineer",
        "name": "Nabil Moreau", "phone": "+1 202 555 0111",
        "email": "tm-demo-11@example.invalid",
        "city": "Bordeaux, France", "level": "Intermédiaire",
        "headline": "Étudiant en informatique, avec un projet de classification "
                    "de textes et une initiation aux modèles génératifs.",
        "education": "Licence Informatique — École du Littoral "
                     "(établissement fictif), 2023–2026.",
        "experience": [
            "Projet de cours : préparation d'un corpus court avec Python, "
            "tokenisation et comparaison d'un modèle de classification "
            "Scikit-learn avec une baseline.",
            "J'ai consulté un modèle Transformers pré-entraîné dans un notebook "
            "guidé. Je n'ai pas entraîné de grand modèle ni évalué son usage "
            "en production.",
        ],
        "projects": [
            "Exercices de prompts pour reformuler des textes ; les sorties "
            "ont été vérifiées sur un petit échantillon.",
            "Travail de groupe avec dépôt Git et présentation des limites "
            "des données disponibles.",
        ],
        "technical": ["Python", "NLP", "Transformers", "Scikit-learn",
                      "Prompt Engineering", "Git"],
        "soft": ["Teamwork", "Communication", "Adaptability"],
        "languages": "Français courant, anglais intermédiaire.",
    },
    {
        "id": "TM-DEMO-12", "job": "nlp_engineer",
        "name": "Maya El Idrissi", "phone": "+1 202 555 0112",
        "email": "tm-demo-12@example.invalid",
        "city": "Nancy, France", "level": "Adéquation faible",
        "headline": "Étudiante en communication éditoriale, intéressée par "
                    "les nouveaux outils de langage.",
        "education": "Licence Communication — Institut des Arts Narratifs "
                     "(établissement fictif), 2023–2026.",
        "experience": [
            "Rédaction et relecture de contenus pour une association fictive. "
            "J'ai appris à adapter le ton à différents publics, sans développer "
            "de logiciel de traitement automatique du langage.",
            "J'ai utilisé un assistant génératif pour explorer des idées, mais "
            "les résultats n'ont pas fait l'objet d'une évaluation technique "
            "ou d'une intégration logicielle.",
        ],
        "projects": [
            "Projet éditorial collectif avec organisation des retours et "
            "respect des échéances.",
            "Je souhaite apprendre Python et les Transformers ; je n'ai pas "
            "encore réalisé de pipeline NLP.",
        ],
        "technical": ["Generative AI"],
        "soft": ["Communication", "Teamwork", "Time Management"],
        "languages": "Français courant, anglais professionnel.",
    },
]


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(LOG_PATH, encoding="utf-8"),
        ],
    )
    return logging.getLogger("talentmatch_demo")


LOGGER = setup_logging()


class TimeoutTransport(xmlrpc.client.Transport):
    def __init__(self, timeout):
        super().__init__()
        self.timeout = timeout

    def make_connection(self, host):
        connection = super().make_connection(host)
        connection.timeout = self.timeout
        return connection


def escape(value):
    return html.escape(str(value or ""), quote=True)


def candidate_filename(candidate):
    slug = re.sub(
        r"[^a-z0-9]+",
        "-",
        candidate["name"].encode("ascii", "ignore").decode("ascii").lower(),
    ).strip("-")
    return f"{candidate['id']}-{slug}.pdf"


def invariant_canvas(*args, **kwargs):
    kwargs["invariant"] = 1
    return Canvas(*args, **kwargs)


def build_pdf(candidate, job):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / candidate_filename(candidate)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="CVName", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=20, leading=24, textColor=colors.HexColor("#17324D"),
        alignment=TA_CENTER, spaceAfter=2,
    ))
    styles.add(ParagraphStyle(
        name="CVRole", parent=styles["Normal"], fontSize=10,
        leading=14, textColor=colors.HexColor("#0F766E"),
        alignment=TA_CENTER, spaceAfter=7,
    ))
    styles.add(ParagraphStyle(
        name="CVSection", parent=styles["Heading2"], fontSize=11,
        leading=14, textColor=colors.HexColor("#17324D"), spaceBefore=8,
        spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name="CVBody", parent=styles["BodyText"], fontSize=9,
        leading=12.2, spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name="CVContact", parent=styles["Normal"], fontSize=8.5,
        leading=11, textColor=colors.HexColor("#4B5563"),
        alignment=TA_CENTER, spaceAfter=5,
    ))

    document = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title=f"CV fictif — {candidate['name']}",
        author="TalentMatch AI — démonstration fictive",
    )
    story = [
        Paragraph(escape(candidate["name"]), styles["CVName"]),
        Paragraph(escape(job["name"]), styles["CVRole"]),
        Paragraph(
            f"{escape(candidate['city'])} · {escape(candidate['email'])} · "
            f"{escape(candidate['phone'])}",
            styles["CVContact"],
        ),
        HRFlowable(width="100%", thickness=1, color=colors.HexColor("#0F766E")),
        Paragraph("Profil", styles["CVSection"]),
        Paragraph(escape(candidate["headline"]), styles["CVBody"]),
        Paragraph("Formation", styles["CVSection"]),
        Paragraph(escape(candidate["education"]), styles["CVBody"]),
        Paragraph("Expériences", styles["CVSection"]),
    ]
    story.extend(
        Paragraph(f"• {escape(item)}", styles["CVBody"])
        for item in candidate["experience"]
    )
    story.append(Paragraph("Projets", styles["CVSection"]))
    story.extend(
        Paragraph(f"• {escape(item)}", styles["CVBody"])
        for item in candidate["projects"]
    )
    story.extend([
        Paragraph("Compétences techniques", styles["CVSection"]),
        Paragraph(escape(", ".join(candidate["technical"])), styles["CVBody"]),
        Paragraph("Compétences comportementales", styles["CVSection"]),
        Paragraph(escape(", ".join(candidate["soft"])), styles["CVBody"]),
        Paragraph("Langues", styles["CVSection"]),
        Paragraph(escape(candidate["languages"]), styles["CVBody"]),
        Spacer(1, 4),
        Paragraph(
            "Document entièrement fictif créé pour une démonstration "
            "pédagogique TalentMatch AI.",
            styles["CVContact"],
        ),
    ])
    document.build(story, canvasmaker=invariant_canvas)

    reader = PdfReader(str(path))
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
    if len(reader.pages) < 1 or len(extracted.strip()) < 400:
        raise RuntimeError(f"Le PDF généré est incomplet ou non textuel : {path}")
    if candidate["name"] not in extracted or "Expériences" not in extracted:
        raise RuntimeError(f"Le texte attendu manque dans le PDF : {path}")
    return path, path.read_bytes(), extracted


class Odoo:
    def __init__(self, login, password):
        self.login = login
        self.password = password
        self.common = xmlrpc.client.ServerProxy(
            ODOO_URL + "/xmlrpc/2/common",
            transport=TimeoutTransport(1800),
            allow_none=True,
        )
        self.version = self.common.version()
        if self.version.get("server_serie") != "20.0":
            raise RuntimeError(
                f"Version Odoo inattendue: {self.version.get('server_serie')!r}"
            )
        self.uid = self.common.authenticate(
            DATABASE, login, password, {}
        )
        if not self.uid:
            raise RuntimeError("Authentification Odoo refusée.")
        self.models = xmlrpc.client.ServerProxy(
            ODOO_URL + "/xmlrpc/2/object",
            transport=TimeoutTransport(1800),
            allow_none=True,
        )

    def call(self, model, method, args=None, kwargs=None):
        return self.models.execute_kw(
            DATABASE,
            self.uid,
            self.password,
            model,
            method,
            args or [],
            kwargs or {},
        )


def validate_preconditions(odoo):
    if DATABASE != "TalentMatchInstallTest_20261106":
        raise RuntimeError("La base cible n'est pas autorisée.")
    modules = odoo.call(
        "ir.module.module",
        "search_read",
        [[("name", "in", ["talentmatch", "hr_recruitment",
                         "hr_recruitment_skills"])]],
        {"fields": ["name", "state", "latest_version"], "limit": 10},
    )
    installed = {item["name"]: item for item in modules}
    for module in ("talentmatch", "hr_recruitment", "hr_recruitment_skills"):
        if installed.get(module, {}).get("state") != "installed":
            raise RuntimeError(f"Le module requis {module} n'est pas installé.")
    if not odoo.call(
        "res.users",
        "has_group",
        [odoo.uid, "hr_recruitment.group_hr_recruitment_user"],
    ):
        raise RuntimeError(
            "L'utilisateur API n'a pas le groupe responsable du recrutement."
        )
    company = odoo.call(
        "res.company", "search_read", [[]],
        {"fields": ["id", "name"], "limit": 1},
    )
    if not company:
        raise RuntimeError("Aucune société Odoo disponible pour les offres.")
    LOGGER.info(
        "Préconditions validées: base=%s, uid=%s, modules=%s, société=%s",
        DATABASE,
        odoo.uid,
        ", ".join(sorted(installed)),
        company[0]["name"],
    )
    return company[0]["id"]


def get_or_create_skill_type(odoo):
    records = odoo.call(
        "hr.skill.type",
        "search_read",
        [[("name", "=", TECHNICAL_TYPE)]],
        {"fields": ["id", "name"], "limit": 2},
    )
    if len(records) > 1:
        raise RuntimeError(f"Type de compétence dupliqué: {TECHNICAL_TYPE}")
    if records:
        return records[0]["id"]
    return odoo.call("hr.skill.type", "create", [{
        "name": TECHNICAL_TYPE,
        "skill_ids": [[0, 0, {"name": BOOTSTRAP_TECHNICAL_SKILL}]],
        "skill_level_ids": [
            [0, 0, {"name": "Beginner", "level_progress": 15,
                    "default_level": True}],
            [0, 0, {"name": "Elementary", "level_progress": 25}],
            [0, 0, {"name": "Intermediate", "level_progress": 50}],
            [0, 0, {"name": "Advanced", "level_progress": 80}],
            [0, 0, {"name": "Expert", "level_progress": 100}],
        ],
    }])


def get_skill_catalog(odoo, technical_type_id):
    technical_levels = odoo.call(
        "hr.skill.level", "search_read",
        [[("skill_type_id", "=", technical_type_id)]],
        {"fields": ["id", "name", "level_progress", "default_level"]},
    )
    level_by_name = {item["name"]: item["id"] for item in technical_levels}
    if "Intermediate" not in level_by_name:
        raise RuntimeError("Le niveau technique Intermediate est introuvable.")

    soft_types = odoo.call(
        "hr.skill.type", "search_read",
        [[("name", "=", "Soft Skills")]],
        {"fields": ["id", "name"], "limit": 2},
    )
    if len(soft_types) != 1:
        raise RuntimeError("Le type Odoo natif Soft Skills est introuvable.")
    soft_type_id = soft_types[0]["id"]
    soft_skills = odoo.call(
        "hr.skill", "search_read",
        [[("skill_type_id", "=", soft_type_id)]],
        {"fields": ["id", "name", "skill_type_id"]},
    )
    soft_skill_ids = {item["name"]: item["id"] for item in soft_skills}
    soft_levels = odoo.call(
        "hr.skill.level", "search_read",
        [[("skill_type_id", "=", soft_type_id)]],
        {"fields": ["id", "name", "level_progress"]},
    )
    if not soft_levels:
        raise RuntimeError("Aucun niveau Odoo n'est disponible pour Soft Skills.")
    soft_level_id = next(
        (level["id"] for level in soft_levels
         if level["name"] == "Advanced"),
        soft_levels[0]["id"],
    )

    technical_names = sorted({
        skill
        for job in JOBS.values()
        for skill in job["skills"]
        if skill not in soft_skill_ids
    })
    technical_skills = odoo.call(
        "hr.skill", "search_read",
        [[("skill_type_id", "=", technical_type_id)]],
        {"fields": ["id", "name", "skill_type_id"]},
    )
    technical_skill_ids = {item["name"]: item["id"] for item in technical_skills}
    for name in technical_names:
        if name in technical_skill_ids:
            continue
        existing = odoo.call(
            "hr.skill", "search_read",
            [[("name", "=", name)]],
            {"fields": ["id", "name", "skill_type_id"], "limit": 2},
        )
        if existing:
            raise RuntimeError(
                f"La compétence {name!r} existe hors du type technique "
                "de démonstration; aucune donnée ne sera modifiée."
            )
        skill_id = odoo.call("hr.skill", "create", [{
            "name": name,
            "skill_type_id": technical_type_id,
        }])
        technical_skill_ids[name] = skill_id
        LOGGER.info("Compétence technique Odoo créée: %s", name)

    missing_soft = sorted({
        skill
        for job in JOBS.values()
        for skill in job["skills"]
        if skill in {
            "Problem-Solving", "Critical Thinking", "Communication",
            "Teamwork", "Organizational", "Decision-Making",
            "Time Management", "Adaptability",
        } and skill not in soft_skill_ids
    })
    if missing_soft:
        raise RuntimeError(
            "Compétences comportementales natives manquantes: "
            + ", ".join(missing_soft)
        )

    return {
        "technical_ids": technical_skill_ids,
        "technical_type_id": technical_type_id,
        "technical_level_id": level_by_name["Intermediate"],
        "soft_ids": soft_skill_ids,
        "soft_type_id": soft_type_id,
        "soft_level_id": soft_level_id,
    }


def preflight_name_collisions(odoo):
    for job in JOBS.values():
        existing = odoo.call(
            "hr.job", "search_read",
            [[("name", "=", job["name"])]],
            {"fields": ["id", "name", "description"], "limit": 10},
        )
        for record in existing:
            if DEMO_MARKER not in (record.get("description") or ""):
                raise RuntimeError(
                    f"Une offre nommée {job['name']!r} existe déjà sans "
                    "marqueur TalentMatch; arrêt sans modification."
                )
    for candidate in CANDIDATES:
        existing = odoo.call(
            "hr.applicant", "search_read",
            [[("email_from", "=", candidate["email"])]],
            {"fields": ["id", "partner_name", "email_from", "job_id"], "limit": 3},
        )
        if len(existing) > 1:
            raise RuntimeError(
                f"Plusieurs candidatures utilisent {candidate['email']}."
            )
        if existing and existing[0]["partner_name"] != candidate["name"]:
            raise RuntimeError(
                f"L'adresse réservée {candidate['email']} appartient à une "
                "autre candidature; arrêt sans modification."
            )
        if existing:
            current_job = existing[0].get("job_id")
            if not current_job or current_job[1] != JOBS[candidate["job"]]["name"]:
                raise RuntimeError(
                    f"La candidature {candidate['id']} existe mais n'est pas "
                    "associée à l'offre attendue; arrêt sans modification."
                )
            job_record = odoo.call(
                "hr.job", "read", [[current_job[0]]],
                {"fields": ["description"]},
            )[0]
            if DEMO_MARKER not in (job_record.get("description") or ""):
                raise RuntimeError(
                    f"L'offre de {candidate['id']} n'est pas identifiée comme "
                    "offre de démonstration; arrêt sans modification."
                )


def get_or_create_jobs(odoo, company_id, catalog):
    job_ids = {}
    created_count = 0
    for key, job in JOBS.items():
        marked_description = (
            f"<p><strong>{DEMO_MARKER} — dossier fictif</strong></p>"
            + job["description"]
        )
        existing = odoo.call(
            "hr.job", "search_read",
            [[("name", "=", job["name"]),
              ("description", "ilike", DEMO_MARKER)]],
            {"fields": ["id", "name", "description"], "limit": 2},
        )
        if len(existing) > 1:
            raise RuntimeError(f"Offre de démonstration dupliquée: {job['name']}")
        if existing:
            job_id = existing[0]["id"]
        else:
            skill_commands = []
            for name in job["skills"]:
                is_soft = name in catalog["soft_ids"]
                skill_commands.append([0, 0, {
                    "skill_type_id": (
                        catalog["soft_type_id"]
                        if is_soft else catalog["technical_type_id"]
                    ),
                    "skill_id": (
                        catalog["soft_ids"][name]
                        if is_soft else catalog["technical_ids"][name]
                    ),
                    "skill_level_id": (
                        catalog["soft_level_id"]
                        if is_soft else catalog["technical_level_id"]
                    ),
                }])
            job_id = odoo.call("hr.job", "create", [{
                "name": job["name"],
                "description": marked_description,
                "company_id": company_id,
                "job_skill_ids": skill_commands,
            }])
            LOGGER.info(
                "Offre créée: %s (id=%s, compétences=%d)",
                job["name"], job_id, len(skill_commands),
            )
            created_count += 1
        current = odoo.call(
            "hr.job", "read", [[job_id]],
            {"fields": ["job_skill_ids", "company_id", "name"]},
        )[0]
        skill_lines = odoo.call(
            "hr.job.skill", "read", [current.get("job_skill_ids") or []],
            {"fields": ["skill_id"]},
        )
        current_skill_names = sorted(
            line["skill_id"][1]
            for line in skill_lines
            if line.get("skill_id")
        )
        expected_skill_names = sorted(job["skills"])
        if (
            current_skill_names != expected_skill_names
            or current["company_id"][0] != company_id
        ):
            raise RuntimeError(
                f"L'offre {job['name']} ne correspond pas exactement à la "
                "configuration de démonstration; aucun résultat IA ne sera lancé."
            )
        job_ids[key] = job_id
    return job_ids, created_count


def get_or_create_applicant(odoo, candidate, job_id, company_id):
    existing = odoo.call(
        "hr.applicant", "search_read",
        [[("email_from", "=", candidate["email"])]],
        {"fields": ["id", "partner_name", "email_from", "job_id",
                    "company_id"], "limit": 2},
    )
    if existing:
        record = existing[0]
        linked_job_id = record["job_id"][0] if record["job_id"] else False
        if record["partner_name"] != candidate["name"] or linked_job_id != job_id:
            raise RuntimeError(
                f"La candidature {candidate['id']} existe avec des valeurs "
                "différentes; elle n'a pas été modifiée."
            )
        return record["id"], False
    applicant_id = odoo.call("hr.applicant", "create", [{
        "partner_name": candidate["name"],
        "email_from": candidate["email"],
        "partner_phone": candidate["phone"],
        "job_id": job_id,
        "company_id": company_id,
    }])
    LOGGER.info(
        "Candidature créée: %s pour %s (id=%s)",
        candidate["name"], JOBS[candidate["job"]]["name"], applicant_id,
    )
    return applicant_id, True


def attach_pdf(odoo, applicant_id, filename, content):
    checksum = hashlib.sha1(content).hexdigest()
    existing = odoo.call(
        "ir.attachment", "search_read",
        [[("res_model", "=", "hr.applicant"),
          ("res_id", "=", applicant_id),
          ("name", "=", filename)]],
        {"fields": ["id", "name", "checksum", "file_size"], "limit": 3},
    )
    if len(existing) > 1:
        raise RuntimeError(f"Pièce jointe dupliquée: {filename}")
    if existing:
        if existing[0].get("checksum") != checksum:
            raise RuntimeError(
                f"La pièce jointe existante {filename} diffère du PDF généré; "
                "aucun remplacement automatique n'est effectué."
            )
        return existing[0]["id"], False
    attachment_id = odoo.call("ir.attachment", "create", [{
        "name": filename,
        "type": "binary",
        "raw": base64.b64encode(content).decode("ascii"),
        "res_model": "hr.applicant",
        "res_id": applicant_id,
    }])
    attachment = odoo.call(
        "ir.attachment", "read", [[attachment_id]],
        {"fields": ["id", "name", "checksum", "file_size", "mimetype",
                    "res_model", "res_id"]},
    )[0]
    if attachment.get("checksum") != checksum:
        raise RuntimeError(
            f"Le checksum de la pièce jointe {filename} ne correspond pas "
            "au PDF généré."
        )
    if attachment.get("file_size") != len(content):
        raise RuntimeError(
            f"La taille de la pièce jointe {filename} est incorrecte."
        )
    LOGGER.info(
        "CV PDF attaché: %s (id=%s, %d octets, SHA-1=%s)",
        filename, attachment_id, len(content), checksum,
    )
    return attachment_id, True


def analyze_applicant(odoo, candidate, applicant_id):
    current = odoo.call(
        "hr.applicant", "read", [[applicant_id]],
        {"fields": [
            "talentmatch_analysis_state",
            "talentmatch_analysis_is_stale",
            "talentmatch_last_successful_analysis_id",
            "talentmatch_current_analysis_id",
            "talentmatch_score",
            "talentmatch_total_skills",
            "talentmatch_analysis_error",
        ]},
    )[0]
    if (
        current["talentmatch_analysis_state"] == "analyzed"
        and current["talentmatch_last_successful_analysis_id"]
        and not current["talentmatch_analysis_is_stale"]
    ):
        LOGGER.info(
            "Analyse déjà réussie et actuelle; aucune relance: %s (id=%s)",
            candidate["id"], applicant_id,
        )
        return {
            "candidate_id": candidate["id"],
            "applicant_id": applicant_id,
            "outcome": "skipped_current",
            "state": current["talentmatch_analysis_state"],
            "score": current["talentmatch_score"],
            "total_skills": current["talentmatch_total_skills"],
        }

    started = time.monotonic()
    action_result = odoo.call(
        "hr.applicant", "action_analyze_cv", [[applicant_id]]
    )
    elapsed = round(time.monotonic() - started, 2)
    current = odoo.call(
        "hr.applicant", "read", [[applicant_id]],
        {"fields": [
            "talentmatch_analysis_state",
            "talentmatch_analysis_is_stale",
            "talentmatch_last_successful_analysis_id",
            "talentmatch_current_analysis_id",
            "talentmatch_score",
            "talentmatch_total_skills",
            "talentmatch_demonstrated_count",
            "talentmatch_mentioned_count",
            "talentmatch_unconfirmed_count",
            "talentmatch_analysis_error",
            "talentmatch_cv_text",
        ]},
    )[0]

    if current.get("talentmatch_current_analysis_id"):
        current_analysis_id = current["talentmatch_current_analysis_id"][0]
        analysis = odoo.call(
            "talentmatch.analysis", "read", [[current_analysis_id]],
            {"fields": ["state", "result_json", "expected_skill_names",
                        "error_detail", "duration_seconds", "review_ids"]},
        )[0]
    else:
        analysis = {}

    outcome = "success" if (
        analysis.get("state") == "analyzed"
        and current.get("talentmatch_analysis_state") == "analyzed"
        and not current.get("talentmatch_analysis_is_stale")
    ) else "error"
    result = {
        "candidate_id": candidate["id"],
        "applicant_id": applicant_id,
        "outcome": outcome,
        "state": current.get("talentmatch_analysis_state"),
        "duration_seconds": elapsed,
        "score": current.get("talentmatch_score"),
        "total_skills": current.get("talentmatch_total_skills"),
        "demonstrated": current.get("talentmatch_demonstrated_count"),
        "mentioned": current.get("talentmatch_mentioned_count"),
        "unconfirmed": current.get("talentmatch_unconfirmed_count"),
        "error": (
            current.get("talentmatch_analysis_error")
            or analysis.get("error_detail")
            or ""
        ),
        "analysis_id": (
            current["talentmatch_current_analysis_id"][0]
            if current.get("talentmatch_current_analysis_id") else None
        ),
    }
    if outcome == "success":
        try:
            result_json = json.loads(analysis.get("result_json") or "{}")
        except (TypeError, ValueError):
            result_json = {}
        skills = result_json.get("skills", {})
        quotes = [
            item.get("excerpt", "")
            for item in skills.values()
            if item.get("status") == "demonstrated"
        ]
        cv_text = current.get("talentmatch_cv_text") or ""
        result["verified_demonstrated_quotes"] = sum(
            bool(quote) and quote.casefold() in cv_text.casefold()
            for quote in quotes
        )
        result["demonstrated_quotes"] = len(quotes)
        result["history_review_rows"] = len(analysis.get("review_ids") or [])
    else:
        notification = action_result.get("params", {}) if isinstance(
            action_result, dict
        ) else {}
        result["notification"] = notification.get("message", "")
    LOGGER.info(
        "Analyse %s: %s, score=%s, compétences=%s, durée=%ss%s",
        candidate["id"], outcome, result.get("score"),
        result.get("total_skills"), elapsed,
        f", erreur={result['error']}" if result.get("error") else "",
    )
    return result


def verify_dashboard_and_comparison(odoo, applicant_ids_by_job):
    applicant_ids = [
        applicant_id
        for ids in applicant_ids_by_job.values()
        for applicant_id in ids
    ]
    actions = odoo.call(
        "ir.actions.act_window", "search_read",
        [[("name", "=", "TalentMatch AI"),
          ("res_model", "=", "hr.applicant")]],
        {"fields": ["id", "name", "domain", "view_mode"], "limit": 5},
    )
    views = odoo.call(
        "ir.ui.view", "search_read",
        [[("model", "=", "hr.applicant"),
          ("name", "in", ["talentmatch.applicant.graph",
                          "talentmatch.applicant.pivot"])]],
        {"fields": ["id", "name", "type", "active"], "limit": 10},
    )
    dashboard_count = odoo.call(
        "hr.applicant", "search_count",
        [[("id", "in", applicant_ids),
          ("talentmatch_total_skills", ">", 0),
          ("talentmatch_analysis_is_stale", "=", False)]],
    )
    comparisons = {}
    for job_key, ids in applicant_ids_by_job.items():
        if len(ids) < 2:
            comparisons[job_key] = "not_enough_candidates"
            continue
        try:
            action = odoo.call(
                "hr.applicant", "action_open_comparison", [ids]
            )
            comparisons[job_key] = (
                "available"
                if action.get("res_model") == "talentmatch.comparison.wizard"
                else "unexpected_action"
            )
        except xmlrpc.client.Fault as error:
            comparisons[job_key] = f"rejected: {error.faultString[:240]}"

    dashboard = {
        "action_count": len(actions),
        "action": actions[0] if actions else None,
        "graph_views": [
            view for view in views if view.get("type") == "graph"
        ],
        "pivot_views": [
            view for view in views if view.get("type") == "pivot"
        ],
        "eligible_applicants": dashboard_count,
        "comparison_by_job": comparisons,
    }
    LOGGER.info(
        "Dashboard vérifié: action=%s, candidatures éligibles=%s, "
        "graphes=%s, pivots=%s, comparaisons=%s",
        dashboard["action_count"], dashboard_count,
        len(dashboard["graph_views"]), len(dashboard["pivot_views"]),
        comparisons,
    )
    return dashboard


def verify_demo_records(odoo, applicant_ids_by_job, job_ids):
    applicant_ids = [
        applicant_id
        for ids in applicant_ids_by_job.values()
        for applicant_id in ids
    ]
    expected_by_email = {item["email"]: item for item in CANDIDATES}
    applicants = odoo.call(
        "hr.applicant", "search_read",
        [[("id", "in", applicant_ids)]],
        {"fields": [
            "id", "partner_name", "email_from", "job_id",
            "talentmatch_analysis_state", "talentmatch_analysis_is_stale",
            "talentmatch_last_successful_analysis_id",
            "talentmatch_current_analysis_id", "talentmatch_score",
            "talentmatch_total_skills",
        ], "limit": len(CANDIDATES) + 1},
    )
    if len(applicants) != len(CANDIDATES):
        raise RuntimeError(
            f"Vérification finale: {len(applicants)} candidatures sur "
            f"{len(CANDIDATES)} attendues."
        )

    attachment_count = 0
    successful = 0
    failed = 0
    scores = []
    applicant_results = []
    for record in applicants:
        candidate = expected_by_email[record["email_from"]]
        expected_job_id = job_ids[candidate["job"]]
        if (
            record["partner_name"] != candidate["name"]
            or not record["job_id"]
            or record["job_id"][0] != expected_job_id
        ):
            raise RuntimeError(
                f"Vérification finale: association incorrecte pour "
                f"{candidate['id']}."
            )

        filename = candidate_filename(candidate)
        attachments = odoo.call(
            "ir.attachment", "search_read",
            [[("res_model", "=", "hr.applicant"),
              ("res_id", "=", record["id"]),
              ("name", "=", filename)]],
            {"fields": ["id", "checksum", "file_size", "mimetype"], "limit": 2},
        )
        if (
            len(attachments) != 1
            or attachments[0].get("mimetype") != "application/pdf"
            or not attachments[0].get("checksum")
            or not attachments[0].get("file_size")
        ):
            raise RuntimeError(
                f"Vérification finale: le CV PDF de {candidate['id']} "
                "n'est pas attaché ou n'est pas valide."
            )
        attachment_count += 1

        analysis_id = (
            record["talentmatch_current_analysis_id"][0]
            if record.get("talentmatch_current_analysis_id") else None
        )
        is_current_success = (
            record["talentmatch_analysis_state"] == "analyzed"
            and record.get("talentmatch_last_successful_analysis_id")
            and not record["talentmatch_analysis_is_stale"]
        )
        if is_current_success:
            successful += 1
            scores.append({
                "candidate_id": candidate["id"],
                "score": record["talentmatch_score"],
                "skills_evaluated": record["talentmatch_total_skills"],
            })
        elif record["talentmatch_analysis_state"] == "error":
            failed += 1
        applicant_results.append({
            "candidate_id": candidate["id"],
            "applicant_id": record["id"],
            "job": candidate["job"],
            "state": record["talentmatch_analysis_state"],
            "stale": record["talentmatch_analysis_is_stale"],
            "analysis_id": analysis_id,
        })

    history = odoo.call(
        "talentmatch.analysis", "search_read",
        [[("applicant_id", "in", applicant_ids)]],
        {"fields": ["id", "state", "review_ids"], "limit": 1000},
    )
    return {
        "candidates_verified": len(applicants),
        "pdfs_verified_attached": attachment_count,
        "successful_current_analyses": successful,
        "failed_current_analyses": failed,
        "analysis_history_records": len(history),
        "skill_review_records": sum(
            len(item.get("review_ids") or []) for item in history
        ),
        "scores_from_persisted_records": scores,
        "applicants": applicant_results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Create/reuse the fictional records and run real analyses.",
    )
    parser.add_argument(
        "--skip-analysis",
        action="store_true",
        help="Create offers, applicants and PDFs but do not analyze CVs.",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Retry analyses previously left in an error state.",
    )
    args = parser.parse_args()
    if not args.apply:
        parser.error("Aucune écriture sans --apply explicite.")
    if args.skip_analysis:
        LOGGER.info("Option --skip-analysis active; aucun moteur IA ne sera appelé.")

    login = os.environ.get("TALENTMATCH_ODOO_LOGIN", "admin")
    password = os.environ.get("TALENTMATCH_ODOO_PASSWORD") or getpass.getpass(
        f"Mot de passe Odoo pour {login} sur {DATABASE}: "
    )
    odoo = Odoo(login, password)
    company_id = validate_preconditions(odoo)
    preflight_name_collisions(odoo)

    generated_pdfs = {}
    for candidate in CANDIDATES:
        generated_pdfs[candidate["id"]] = build_pdf(
            candidate, JOBS[candidate["job"]]
        )
        path, _, extracted_text = generated_pdfs[candidate["id"]]
        LOGGER.info(
            "PDF local validé avant toute écriture Odoo: %s (%d pages, "
            "%d caractères extraits)",
            path.name, len(PdfReader(str(path)).pages), len(extracted_text),
        )

    technical_type_id = get_or_create_skill_type(odoo)
    catalog = get_skill_catalog(odoo, technical_type_id)
    jobs, jobs_created = get_or_create_jobs(odoo, company_id, catalog)

    applicant_ids_by_job = {key: [] for key in JOBS}
    attachments_created = 0
    applicants_created = 0
    pdfs_created = len(generated_pdfs)
    analysis_results = []

    for candidate in CANDIDATES:
        job_id = jobs[candidate["job"]]
        applicant_id, created = get_or_create_applicant(
            odoo, candidate, job_id, company_id
        )
        applicants_created += int(created)
        applicant_ids_by_job[candidate["job"]].append(applicant_id)

        filename = candidate_filename(candidate)
        pdf_path, pdf_bytes, extracted_text = generated_pdfs[candidate["id"]]
        attachment_id, attachment_created = attach_pdf(
            odoo, applicant_id, filename, pdf_bytes
        )
        attachments_created += int(attachment_created)
        LOGGER.info(
            "PDF local validé: %s (%d pages, %d caractères extraits)",
            pdf_path.name, len(PdfReader(str(pdf_path)).pages),
            len(extracted_text),
        )

        if args.skip_analysis:
            continue

        existing_state = odoo.call(
            "hr.applicant", "read", [[applicant_id]],
            {"fields": ["talentmatch_analysis_state",
                        "talentmatch_last_successful_analysis_id",
                        "talentmatch_analysis_is_stale"]},
        )[0]
        current_success = (
            existing_state["talentmatch_analysis_state"] == "analyzed"
            and existing_state["talentmatch_last_successful_analysis_id"]
            and not existing_state["talentmatch_analysis_is_stale"]
        )
        if current_success:
            LOGGER.info(
                "Analyse actuelle conservée sans nouvelle exécution: %s",
                candidate["id"],
            )
            analysis_results.append(
                analyze_applicant(odoo, candidate, applicant_id)
            )
            continue
        if (
            existing_state["talentmatch_analysis_state"] == "error"
            and not args.retry_failed
        ):
            LOGGER.info(
                "Analyse en erreur conservée; utiliser --retry-failed pour "
                "la relancer: %s", candidate["id"],
            )
            analysis_results.append({
                "candidate_id": candidate["id"],
                "applicant_id": applicant_id,
                "outcome": "skipped_error",
                "state": existing_state["talentmatch_analysis_state"],
            })
            continue
        analysis_results.append(
            analyze_applicant(odoo, candidate, applicant_id)
        )

    dashboard = verify_dashboard_and_comparison(
        odoo, applicant_ids_by_job
    )
    verification = verify_demo_records(
        odoo, applicant_ids_by_job, jobs
    )
    summary = {
        "database": DATABASE,
        "module_version": "20.0.1.1.0",
        "offers_configured": len(jobs),
        "offers_created_this_run": jobs_created,
        "applicants_total_expected": len(CANDIDATES),
        "applicants_created_this_run": applicants_created,
        "pdfs_generated_this_run": pdfs_created,
        "attachments_created_this_run": attachments_created,
        "successful_analyses_this_run": sum(
            result["outcome"] == "success" for result in analysis_results
        ),
        "failed_analyses_this_run": sum(
            result["outcome"] == "error" for result in analysis_results
        ),
        "successful_analyses_current": verification[
            "successful_current_analyses"
        ],
        "failed_analyses_current": verification["failed_current_analyses"],
        "analysis_results": analysis_results,
        "verification": verification,
        "dashboard": dashboard,
    }
    result_path = Path(__file__).resolve().parent / "demo_generation_result.json"
    result_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    LOGGER.info("Résumé enregistré: %s", result_path)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        LOGGER.exception("Génération arrêtée; vérifier le journal avant relance.")
        raise
