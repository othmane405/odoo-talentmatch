
# -*- coding: utf-8 -*-

import re
import json
import base64
import html
import logging
import time
import unicodedata
import urllib.request
import urllib.error

from io import BytesIO

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from PyPDF2 import PdfReader
from sentence_transformers import SentenceTransformer, util

_logger = logging.getLogger(__name__)


# ============================================================
# CONFIGURATION TALENTMATCH AI
# ============================================================

EMBEDDING_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"

OLLAMA_MODEL = "qwen3:8b"

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"

OLLAMA_TIMEOUT = 240

SKILLS_PER_BATCH = 3

TOP_CHUNKS_PER_SKILL = 2

MAX_WORDS_PER_CHUNK = 70

CHUNK_OVERLAP = 12

_TALENTMATCH_MODEL = None
_TALENTMATCH_ACCESS_GROUP = "hr_recruitment.group_hr_recruitment_user"


# ============================================================
# CHARGEMENT DU MODELE MULTILINGUE
# ============================================================

def _get_embedding_model():

    global _TALENTMATCH_MODEL

    if _TALENTMATCH_MODEL is None:

        _TALENTMATCH_MODEL = SentenceTransformer(
            EMBEDDING_MODEL
        )

    return _TALENTMATCH_MODEL


# ============================================================
# NORMALISATION DES TEXTES
# ============================================================

def _normalize_text(text):

    text = (text or "").lower().strip()

    text = unicodedata.normalize("NFKD", text)

    text = "".join(
        char
        for char in text
        if not unicodedata.combining(char)
    )

    text = re.sub(
        r"[^a-z0-9+#]+",
        " ",
        text
    )

    return re.sub(
        r"\s+",
        " ",
        text
    ).strip()


# ============================================================
# MODELE ODOO
# ============================================================

class HrApplicant(models.Model):

    _inherit = "hr.applicant"

    # ========================================================
    # CHAMPS TALENTMATCH
    # ========================================================

    talentmatch_score = fields.Float(
        string="Couverture des preuves fortes (%)",
        digits=(5, 2),
        aggregator="avg",
        help=(
            "Part des compétences attendues pour lesquelles une preuve "
            "textuelle vérifiée a été classée comme démontrée. "
            "Ce pourcentage n'est pas une probabilité."
        ),
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_detected_skills = fields.Text(
        string="Compétences démontrées",
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_missing_skills = fields.Text(
        string="Compétences à vérifier",
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_cv_text = fields.Text(
        string="Texte extrait du CV",
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_evidence = fields.Text(
        string="Preuves de correspondance IA",
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_evidence_report = fields.Html(
        string="Cartographie des preuves",
        readonly=True,
        sanitize=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_total_skills = fields.Integer(
        string="Compétences évaluées",
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_demonstrated_count = fields.Integer(
        string="Compétences démontrées",
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_mentioned_count = fields.Integer(
        string="Mentions sans preuve",
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_unconfirmed_count = fields.Integer(
        string="Compétences à vérifier",
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_analysis_state = fields.Selection(
        [
            ("not_analyzed", "Non analysé"),
            ("analyzing", "Analyse en cours"),
            ("analyzed", "Analysé"),
            ("error", "Échec de l'analyse"),
        ],
        string="État de l'analyse",
        default="not_analyzed",
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_analysis_error = fields.Text(
        string="Détail du dernier échec",
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_analysis_date = fields.Datetime(
        string="Dernière analyse réussie",
        readonly=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_current_analysis_id = fields.Many2one(
        "talentmatch.analysis",
        string="Dernière tentative d'analyse",
        readonly=True,
        copy=False,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_last_successful_analysis_id = fields.Many2one(
        "talentmatch.analysis",
        string="Dernière analyse réussie",
        readonly=True,
        copy=False,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_analysis_is_stale = fields.Boolean(
        string="Analyse à actualiser",
        compute="_compute_talentmatch_analysis_is_stale",
        store=True,
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    talentmatch_analysis_ids = fields.One2many(
        "talentmatch.analysis",
        "applicant_id",
        string="Historique TalentMatch",
        groups=_TALENTMATCH_ACCESS_GROUP,
    )

    @api.depends(
        "talentmatch_total_skills",
        "talentmatch_last_successful_analysis_id",
        "talentmatch_last_successful_analysis_id.state",
        "talentmatch_last_successful_analysis_id.job_id",
        "talentmatch_last_successful_analysis_id.expected_skill_names",
        "job_id",
        "job_id.job_skill_ids.skill_id.name",
        "attachment_ids",
        "attachment_ids.mimetype",
        "attachment_ids.checksum",
    )
    def _compute_talentmatch_analysis_is_stale(self):
        for applicant in self:
            analysis = applicant.talentmatch_last_successful_analysis_id
            if not applicant.talentmatch_total_skills:
                applicant.talentmatch_analysis_is_stale = False
                continue
            if not analysis or analysis.state != "analyzed":
                applicant.talentmatch_analysis_is_stale = True
                continue
            try:
                analyzed_skills = json.loads(
                    analysis.expected_skill_names or "[]"
                )
            except (TypeError, ValueError):
                applicant.talentmatch_analysis_is_stale = True
                continue
            current_skills = sorted(set(
                name.strip()
                for name in applicant.job_id.job_skill_ids.mapped(
                    "skill_id.name"
                )
                if name and name.strip()
            ))
            current_cv = applicant._get_talentmatch_cv_attachment()
            applicant.talentmatch_analysis_is_stale = (
                analysis.job_id != applicant.job_id
                or analyzed_skills != current_skills
                or analysis.cv_attachment_id != current_cv
                or analysis.cv_attachment_checksum
                != (current_cv.checksum if current_cv else False)
            )

    def _check_talentmatch_access(self):
        if not self.env.user.has_group(_TALENTMATCH_ACCESS_GROUP):
            raise AccessError(
                "L'accès aux analyses TalentMatch est réservé aux responsables "
                "du recrutement."
            )

    # ========================================================
    # DETECTION EXACTE DES COMPETENCES
    # ========================================================

    def _detect_skills(self, text, expected_skills):

        if not text or not expected_skills:
            return []

        normalized_text = _normalize_text(text)

        detected = []

        for skill in expected_skills:

            normalized_skill = _normalize_text(skill)

            if not normalized_skill:
                continue

            pattern = (
                r"(?<![a-z0-9])"
                + re.escape(normalized_skill)
                + r"(?![a-z0-9])"
            )

            if re.search(pattern, normalized_text):

                detected.append(skill)

        return detected

    # ========================================================
    # DECOUPAGE DU CV
    # ========================================================

    def _split_text_into_chunks(self, text):

        if not text:
            return []

        sentences = re.split(
            r"(?<=[.!?])\s+|\n+",
            text
        )

        chunks = []

        for sentence in sentences:

            words = sentence.split()

            if not words:
                continue

            if len(words) <= MAX_WORDS_PER_CHUNK:

                chunks.append(sentence.strip())

                continue

            start = 0

            while start < len(words):

                end = start + MAX_WORDS_PER_CHUNK

                chunk = " ".join(words[start:end])

                if chunk.strip():

                    chunks.append(chunk.strip())

                if end >= len(words):
                    break

                start = end - CHUNK_OVERLAP

        # Suppression des doublons en conservant l'ordre.

        return list(dict.fromkeys(chunks))

    # ========================================================
    # FORMULATIONS DYNAMIQUES DES COMPETENCES
    # ========================================================

    def _build_skill_queries(self, skill):

        skill = str(skill).strip()

        return [

            skill,

            f"Compétence en {skill}.",

            f"Expérience pratique en {skill}.",

            f"Maîtrise et utilisation de {skill}.",

            f"Utilisation de {skill} dans un projet.",

            f"Mise en pratique de {skill}.",

            f"Knowledge and practical experience of {skill}.",

            f"Professional experience using {skill}.",

            f"Ability to apply {skill} in practical situations.",

        ]

    # ========================================================
    # RECHERCHE DES PASSAGES PERTINENTS AVEC MINILM
    # ========================================================

    def _retrieve_skill_evidence(self, expected_skills, cv_text):

        if not expected_skills or not cv_text:

            return {}

        chunks = self._split_text_into_chunks(cv_text)

        if not chunks:
            return {}

        model = _get_embedding_model()

        # Encodage des passages du CV.

        chunk_embeddings = model.encode(
            chunks,
            convert_to_tensor=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )

        candidates = {}

        for skill in expected_skills:

            descriptions = self._build_skill_queries(skill)

            skill_embeddings = model.encode(
                descriptions,
                convert_to_tensor=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )

            similarities = util.cos_sim(
                skill_embeddings,
                chunk_embeddings
            )

            # Meilleure similarité obtenue pour chaque passage.

            chunk_scores = similarities.max(dim=0).values

            top_count = min(
                TOP_CHUNKS_PER_SKILL,
                len(chunks)
            )

            top_indices = chunk_scores.topk(
                top_count
            ).indices.tolist()

            normalized_skill = _normalize_text(skill)
            literal_pattern = (
                r"(?<![a-z0-9])"
                + re.escape(normalized_skill)
                + r"(?![a-z0-9])"
            )
            literal_indices = [
                index
                for index, chunk in enumerate(chunks)
                if normalized_skill
                and re.search(literal_pattern, _normalize_text(chunk))
            ]
            literal_indices = sorted(
                literal_indices,
                key=lambda index: float(chunk_scores[index].item()),
                reverse=True,
            )[:TOP_CHUNKS_PER_SKILL]
            selected_indices = sorted(
                set(top_indices + literal_indices),
                key=lambda index: float(chunk_scores[index].item()),
                reverse=True,
            )

            skill_candidates = []

            for index in selected_indices:

                skill_candidates.append({
                    "text": chunks[index],
                    "similarity": round(
                        float(chunk_scores[index].item()) * 100,
                        2
                    ),
                    "passage_number": index + 1,
                    "literal_match": index in literal_indices,
                })

            candidates[skill] = skill_candidates

        return candidates

    # ========================================================
    # COMMUNICATION AVEC OLLAMA / QWEN3
    # ========================================================

    def _call_ollama(self, prompt):

        payload = {

            "model": OLLAMA_MODEL,

            "messages": [

                {
                    "role": "system",

                    "content": (
                        "Tu es un expert en recrutement "
                        "et en évaluation des compétences. "
                        "Tu dois examiner les preuves fournies "
                        "et ne jamais inventer une information. "
                        "Tu dois répondre exclusivement en JSON."
                    )
                },

                {
                    "role": "user",

                    "content": prompt
                }

            ],

            "stream": False,

            "format": "json",

            "think": False,

            "keep_alive": "10m",

            "options": {
                "temperature": 0,
                "num_ctx": 4096,
                "num_predict": 384,
            }

        }

        request = urllib.request.Request(

            OLLAMA_URL,

            data=json.dumps(
                payload,
                ensure_ascii=False
            ).encode("utf-8"),

            headers={
                "Content-Type": "application/json"
            },

            method="POST"
        )

        try:

            with urllib.request.urlopen(
                request,
                timeout=OLLAMA_TIMEOUT
            ) as response:

                response_data = response.read().decode(
                    "utf-8"
                )

            result = json.loads(response_data)

            content = result.get(
                "message", {}
            ).get(
                "content", ""
            )

            if not content:

                raise ValueError(
                    "Réponse vide du modèle Ollama."
                )

            parsed = json.loads(content)

            if not isinstance(parsed, dict):

                raise ValueError(
                    "Le résultat JSON doit être un objet."
                )

            return parsed

        except TimeoutError as error:

            raise UserError(
                "Qwen3 n'a pas terminé l'analyse dans le délai de "
                f"{OLLAMA_TIMEOUT} secondes. La requête a été limitée "
                "à un petit lot de compétences. Vérifiez la charge de "
                "la machine et relancez l'analyse."
            ) from error

        except urllib.error.URLError as error:

            if isinstance(error.reason, TimeoutError):
                raise UserError(
                    "Qwen3 n'a pas terminé l'analyse dans le délai de "
                    f"{OLLAMA_TIMEOUT} secondes. La requête a été limitée "
                    "à un petit lot de compétences. Vérifiez la charge de "
                    "la machine et relancez l'analyse."
                ) from error

            raise UserError(
                "Impossible de contacter Ollama.\n"
                "Vérifiez que le service Ollama est démarré "
                "et que Qwen3:8b est disponible.\n"
                f"Détail : {str(error)}"
            ) from error

        except (ValueError, KeyError, TypeError) as error:

            raise UserError(
                "La réponse de Qwen3 est invalide.\n"
                f"Détail : {str(error)}"
            ) from error

    # ========================================================
    # VALIDATION INTELLIGENTE AVEC QWEN3
    # ========================================================

    def _validate_skills_with_llm(
        self,
        expected_skills,
        candidates,
        cv_text
    ):

        validated_skills = set()

        evidence = {}

        # Petits lots pour limiter la latence et la taille
        # des réponses structurées de Qwen3.

        for start in range(
            0,
            len(expected_skills),
            SKILLS_PER_BATCH
        ):

            skill_batch = expected_skills[
                start:start + SKILLS_PER_BATCH
            ]

            skills_context = []

            for skill in skill_batch:

                passages = candidates.get(
                    skill,
                    []
                )

                skills_context.append({

                    "skill": skill,

                    "candidate_passages": [

                        {
                            "text": item["text"],
                            "passage_number": item.get("passage_number"),
                            "literal_match": item.get("literal_match", False),
                            "semantic_similarity": item[
                                "similarity"
                            ]

                        }

                        for item in passages

                    ]

                })

            prompt = f"""
Tu es un système intelligent d'évaluation des CV.

Ta mission est de déterminer si un candidat possède
réellement les compétences demandées.

IMPORTANT :
Les compétences peuvent être de nature technique,
scientifique, linguistique, comportementale,
organisationnelle ou professionnelle.

Tu dois analyser chaque compétence indépendamment.

COMPETENCES ET PASSAGES EXTRAITS DU CV :

{json.dumps(skills_context, ensure_ascii=False, indent=2)}

REGLES D'EVALUATION :

1. Une compétence est présente uniquement si les
passages fournis contiennent une preuve suffisante.

2. Accepte les synonymes, les reformulations et les
descriptions indirectes lorsque leur signification
démontre réellement la compétence.

3. Ne confonds pas deux compétences simplement parce
qu'elles appartiennent au même domaine.

4. La connaissance d'un domaine ne prouve pas
automatiquement la maîtrise de toutes ses technologies.

5. Une compétence voisine ne constitue pas une preuve.

6. Pour les compétences comportementales, recherche
une action ou une situation qui démontre réellement
le comportement attendu.

7. Une compétence présente uniquement dans un objectif,
une liste de souhaits ou une description d'offre copiée
dans le CV ne constitue pas une preuve.

8. N'invente aucune expérience, connaissance ou capacité.

9. Distingue strictement :
   - demonstrated : une action ou expérience concrète
     démontre la compétence ;
   - mention_only : la compétence est citée, par exemple
     dans une liste, sans preuve de mise en pratique ;
   - not_found : aucun passage ne fournit d'indice utile.

10. Pour chaque compétence, explique brièvement ta
décision dans le champ reason, en te limitant aux
passages fournis. N'affirme pas qu'une expérience
existe si aucun passage ne la démontre.

11. Retourne evidence comme extrait court (25 mots maximum),
copié exactement d'un passage fourni. Ne reformule jamais
la citation. Sinon retourne une chaîne vide.

12. La raison doit rester concise (20 mots maximum).
Ne considère jamais le score de similarité comme
une preuve en lui-même.

13. Ne transforme pas une absence d'information en
preuve de compétence.

14. Une proximité de mots ou de domaine ne prouve pas une
compétence. Par exemple, « informatique décisionnelle »
ne démontre pas à elle seule la compétence « Decision-Making ».

FORMAT OBLIGATOIRE :

Retourne uniquement un JSON valide :

{{
    "results": [
        {{
            "skill": "Nom exact de la compétence",
            "status": "demonstrated",
            "evidence": "Citation exacte du CV",
            "reason": "Pourquoi cette citation démontre la compétence"
        }},
        {{
            "skill": "Autre compétence",
            "status": "mention_only",
            "evidence": "Citation exacte de la mention dans le CV",
            "reason": "La compétence est seulement mentionnée, sans action démontrée"
        }},
        {{
            "skill": "Compétence non repérée",
            "status": "not_found",
            "evidence": "",
            "reason": "Aucun passage fourni n'apporte d'indice pertinent"
        }}
    ]
}}

Retourne exactement un résultat pour chacune des
compétences fournies, y compris si aucun passage n'est
pertinent. Respecte exactement leurs noms et ne retourne
aucune compétence supplémentaire.
"""

            result = self._call_ollama(prompt)

            results = result.get(
                "results",
                []
            )

            if not isinstance(results, list):

                raise UserError(
                    "Qwen3 a retourné une liste de résultats invalide."
                )

            results_by_skill = {}

            for item in results:

                if not isinstance(item, dict):
                    raise UserError(
                        "Qwen3 a retourné un résultat de compétence invalide."
                    )

                skill = item.get("skill")

                if skill not in skill_batch:
                    raise UserError(
                        "Qwen3 a retourné une compétence inattendue : "
                        f"{skill!r}."
                    )

                if skill in results_by_skill:
                    raise UserError(
                        f"Qwen3 a retourné plusieurs résultats pour "
                        f"la compétence {skill!r}."
                    )

                status = item.get("status")

                if status not in {
                    "demonstrated",
                    "mention_only",
                    "not_found",
                }:
                    raise UserError(
                        f"Qwen3 a fourni un statut invalide pour "
                        f"la compétence {skill!r}."
                    )

                reason = item.get("reason")

                if not isinstance(reason, str) or not reason.strip():
                    raise UserError(
                        f"Qwen3 n'a pas expliqué sa décision pour "
                        f"la compétence {skill!r}."
                    )

                excerpt = item.get("evidence", "")

                if not isinstance(excerpt, str):
                    raise UserError(
                        f"Qwen3 a fourni une preuve invalide pour "
                        f"la compétence {skill!r}."
                    )

                excerpt = excerpt.strip()
                reason = reason.strip()

                # La preuve doit provenir exactement
                # d'un passage candidat fourni à Qwen3.

                candidate_passages = [
                    passage["text"]
                    for passage in candidates.get(
                        skill,
                        []
                    )
                ]

                valid_excerpt = bool(excerpt) and any(
                    excerpt.casefold() in passage.casefold()
                    for passage in candidate_passages
                )

                if excerpt and (
                    not valid_excerpt
                    or excerpt.casefold() not in cv_text.casefold()
                ):
                    excerpt = ""
                    status = "needs_review"
                    reason = (
                        "La citation proposée par le modèle n'a pas "
                        "pu être vérifiée textuellement dans les "
                        "passages transmis et le CV."
                    )

                if status in {"demonstrated", "mention_only"} and not excerpt:
                    status = "needs_review"
                    reason = (
                        "Aucune citation vérifiable n'accompagne "
                        "cette décision ; une vérification humaine est requise."
                    )

                similarity = max(
                    (
                        passage["similarity"]
                        for passage in candidates.get(skill, [])
                        if excerpt
                        and excerpt.casefold() in passage["text"].casefold()
                    ),
                    default=0
                )
                cited_passages = [
                    passage.get("passage_number")
                    for passage in candidates.get(skill, [])
                    if excerpt
                    and excerpt.casefold() in passage["text"].casefold()
                    and passage.get("passage_number")
                ]

                evidence[skill] = {
                    "status": status,
                    "reason": reason,
                    "excerpt": excerpt,
                    "method": "Qwen3:8b",
                    "semantic_similarity": similarity,
                    "passage_numbers": cited_passages,
                }

                results_by_skill[skill] = status

            missing_results = set(skill_batch) - set(results_by_skill)

            if missing_results:
                raise UserError(
                    "Qwen3 n'a pas évalué toutes les compétences du lot : "
                    + ", ".join(sorted(missing_results))
                    + ". Relancez l'analyse."
                )

            validated_skills.update(
                skill
                for skill, status in results_by_skill.items()
                if status == "demonstrated"
            )

        return sorted(validated_skills), evidence

    def _build_evidence_report(self, expected_skills, evidence):

        status_labels = {
            "demonstrated": ("Démontrée", "o_talentmatch_status_demonstrated"),
            "mention_only": ("Mention seule", "o_talentmatch_status_mention"),
            "not_found": ("Non repérée", "o_talentmatch_status_missing"),
            "needs_review": ("À vérifier", "o_talentmatch_status_error"),
        }

        cards = []

        for skill in expected_skills:

            item = evidence[skill]
            label, badge_class = status_labels[item["status"]]
            excerpt = html.escape(item["excerpt"])
            reason = html.escape(item["reason"])
            escaped_skill = html.escape(skill)

            if excerpt:
                passage_numbers = item.get("passage_numbers", [])
                source_html = (
                    '<div class="small text-muted mt-2">Passage(s) CV : '
                    + html.escape(", ".join(map(str, passage_numbers)))
                    + "</div>"
                    if passage_numbers else ""
                )
                excerpt_label = {
                    "demonstrated": "Preuve vérifiée",
                    "mention_only": "Mention repérée",
                    "not_found": "Passage examiné",
                    "needs_review": "Citation à vérifier",
                }[item["status"]]
                quote_html = (
                    f'<div class="small text-muted mt-2">{excerpt_label}</div>'
                    '<blockquote class="border-start border-3 ps-3 mt-2 mb-2">'
                    f'{excerpt}</blockquote>'
                    f'{source_html}'
                )
            else:
                quote_html = (
                    '<p class="text-muted small mt-2 mb-2">'
                    "Aucun extrait vérifiable pour cette compétence."
                    "</p>"
                )

            cards.append(
                '<div class="col-12 col-xl-6 mb-3">'
                '<div class="o_talentmatch_evidence_card o_talentmatch_evidence_surface border rounded-3 p-3 h-100">'
                '<div class="d-flex justify-content-between align-items-center gap-2">'
                f'<h5 class="mb-0">{escaped_skill}</h5>'
                f'<span class="badge rounded-pill {badge_class}">{label}</span>'
                '</div>'
                f'{quote_html}'
                '<p class="small text-muted mb-0">'
                f'<strong>Analyse :</strong> {reason}'
                '</p>'
                '</div>'
                '</div>'
            )

        return (
            '<div class="container-fluid p-0">'
            '<div class="row">'
            + "".join(cards)
            + '</div></div>'
        )

    # ========================================================
    # ANALYSE COMPLETE DU CV
    # ========================================================

    def _get_talentmatch_cv_attachment(self):
        self.ensure_one()
        return self.attachment_ids.filtered(
            lambda attachment: attachment.mimetype == "application/pdf"
        )[:1]

    def action_analyze_cv(self):

        self.ensure_one()
        self._check_talentmatch_access()

        lock_key = (0x544D4154 << 32) | self.id
        self.env.cr.execute(
            "SELECT pg_try_advisory_xact_lock(%s)",
            (lock_key,),
        )
        if not self.env.cr.fetchone()[0]:
            raise UserError(
                "Une analyse est déjà en cours pour cette candidature. "
                "Attendez sa fin avant de la relancer."
            )

        cv_attachment = self._get_talentmatch_cv_attachment()
        analysis = self.env["talentmatch.analysis"].sudo().create({
            "applicant_id": self.id,
            "job_id": self.job_id.id,
            "cv_attachment_id": cv_attachment.id,
            "cv_attachment_write_date": cv_attachment.write_date,
            "cv_attachment_checksum": cv_attachment.checksum,
            "requested_by": self.env.user.id,
            "state": "analyzing",
            "started_at": fields.Datetime.now(),
        })
        self.write({
            "talentmatch_analysis_state": "analyzing",
            "talentmatch_analysis_error": False,
            "talentmatch_current_analysis_id": analysis.id,
        })
        started = time.monotonic()

        try:
            with self.env.cr.savepoint():
                result, skill_results = self._run_cv_analysis()
        except UserError as error:
            duration = time.monotonic() - started
            analysis.write({
                "state": "error",
                "completed_at": fields.Datetime.now(),
                "duration_seconds": duration,
                "embedding_model": EMBEDDING_MODEL,
                "llm_model": OLLAMA_MODEL,
                "error_detail": str(error),
            })
            self.write({
                "talentmatch_analysis_state": "error",
                "talentmatch_analysis_error": str(error),
            })
            return self._analysis_notification(
                title="Analyse TalentMatch échouée",
                message=str(error),
                notification_type="danger",
            )
        except Exception as error:
            _logger.exception(
                "Unexpected TalentMatch analysis error for applicant %s",
                self.id,
            )
            duration = time.monotonic() - started
            message = (
                "Une erreur inattendue a interrompu l'analyse. "
                "Consultez les journaux Odoo pour le détail technique."
            )
            analysis.write({
                "state": "error",
                "completed_at": fields.Datetime.now(),
                "duration_seconds": duration,
                "embedding_model": EMBEDDING_MODEL,
                "llm_model": OLLAMA_MODEL,
                "error_detail": message,
            })
            self.write({
                "talentmatch_analysis_state": "error",
                "talentmatch_analysis_error": message,
            })
            return self._analysis_notification(
                title="Erreur interne TalentMatch",
                message=message,
                notification_type="danger",
            )

        duration = time.monotonic() - started
        result_values = dict(result)
        result_values.update({
            "talentmatch_analysis_state": "analyzed",
            "talentmatch_analysis_error": False,
            "talentmatch_analysis_date": fields.Datetime.now(),
            "talentmatch_current_analysis_id": analysis.id,
            "talentmatch_last_successful_analysis_id": analysis.id,
        })
        self.write(result_values)
        analysis.write({
            "state": "analyzed",
            "completed_at": fields.Datetime.now(),
            "duration_seconds": duration,
            "embedding_model": EMBEDDING_MODEL,
            "llm_model": OLLAMA_MODEL,
            "expected_skill_names": json.dumps(
                sorted(skill_results),
                ensure_ascii=False,
            ),
            "result_json": json.dumps(
                {
                    "skills": skill_results,
                    "job_id": analysis.job_id.id,
                    "job_name": analysis.job_id.display_name,
                    "expected_skill_names": sorted(skill_results),
                    "score": result.get("talentmatch_score", 0),
                    "total_skills": result.get("talentmatch_total_skills", 0),
                    "demonstrated_count": result.get(
                        "talentmatch_demonstrated_count", 0
                    ),
                    "mentioned_count": result.get(
                        "talentmatch_mentioned_count", 0
                    ),
                    "unconfirmed_count": result.get(
                        "talentmatch_unconfirmed_count", 0
                    ),
                },
                ensure_ascii=False,
            ),
        })
        self.env["talentmatch.skill.review"].sudo().create([
            {
                "analysis_id": analysis.id,
                "skill_name": skill_name,
                "ai_status": item["status"],
                "ai_evidence": item["excerpt"],
                "ai_reason": item["reason"],
            }
            for skill_name, item in skill_results.items()
        ])
        return self._analysis_notification(
            title="Analyse TalentMatch terminée",
            message="Les preuves ont été vérifiées et enregistrées.",
            notification_type="success",
        )

    def action_open_comparison(self):
        self._check_talentmatch_access()
        applicants = self
        if len(applicants) < 2:
            raise UserError(
                "Sélectionnez au moins deux candidatures dans la liste."
            )
        if len(applicants.mapped("job_id")) != 1:
            raise UserError(
                "La comparaison est limitée aux candidatures de la même offre."
            )
        if any(
            not applicant.talentmatch_last_successful_analysis_id
            or applicant.talentmatch_last_successful_analysis_id.state
            != "analyzed"
            or applicant.talentmatch_analysis_is_stale
            for applicant in applicants
        ):
            raise UserError(
                "Toutes les candidatures doivent avoir une analyse réussie et "
                "à jour avant la comparaison."
            )
        return {
            "type": "ir.actions.act_window",
            "name": "Comparer les preuves",
            "res_model": "talentmatch.comparison.wizard",
            "view_mode": "form",
            "target": "current",
            "context": {
                "active_model": "hr.applicant",
                "active_ids": applicants.ids,
            },
        }

    def _analysis_notification(self, title, message, notification_type):

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": title,
                "message": message,
                "type": notification_type,
                "sticky": notification_type == "danger",
                "next": {
                    "type": "ir.actions.client",
                    "tag": "reload",
                },
            },
        }

    def _run_cv_analysis(self):

        self.ensure_one()

        # ----------------------------------------------------
        # 1. RECUPERATION DU CV PDF
        # ----------------------------------------------------

        pdf_attachment = self._get_talentmatch_cv_attachment()

        if not pdf_attachment:

            raise UserError(
                "Aucun CV au format PDF n'a été trouvé "
                "pour ce candidat."
            )

        # ----------------------------------------------------
        # 2. EXTRACTION DU TEXTE
        # ----------------------------------------------------

        try:

            pdf_data = pdf_attachment.raw

            if hasattr(pdf_data, "content"):

                pdf_data = pdf_data.content

            if not pdf_data and pdf_attachment.datas:

                pdf_data = base64.b64decode(
                    pdf_attachment.datas
                )

            if isinstance(pdf_data, str):

                pdf_data = base64.b64decode(
                    pdf_data
                )

            if not pdf_data:

                raise ValueError(
                    "Le fichier PDF est vide."
                )

            reader = PdfReader(
                BytesIO(pdf_data)
            )

            if reader.is_encrypted:

                raise ValueError(
                    "Le PDF est protégé par un mot de passe."
                )

            extracted_text = "\n".join(

                page.extract_text() or ""

                for page in reader.pages

            )

        except Exception as error:

            raise UserError(
                "Impossible de lire le CV PDF.\n"
                "Vérifiez le fichier.\n"
                f"Détail : {str(error)}"
            ) from error

        if not extracted_text.strip():

            raise UserError(
                "Aucun texte n'a été détecté dans ce PDF. "
                "Le document est peut-être un scan nécessitant "
                "une reconnaissance OCR."
            )

        # ----------------------------------------------------
        # 3. RECUPERATION DES COMPETENCES DE L'OFFRE
        # ----------------------------------------------------

        if not self.job_id:

            raise UserError(
                "Cette candidature n'est associée "
                "à aucune offre d'emploi."
            )

        expected_skills = sorted(

            set(

                skill.strip()

                for skill in self.job_id.job_skill_ids.mapped(
                    "skill_id.name"
                )

                if skill and skill.strip()

            )

        )

        if not expected_skills:

            raise UserError(
                "Aucune compétence n'est définie dans "
                "l'offre d'emploi. Ajoutez les compétences "
                "attendues avant de lancer l'analyse."
            )

        # ----------------------------------------------------
        # 4. DETECTION EXACTE
        # ----------------------------------------------------

        exact_matches = self._detect_skills(
            extracted_text,
            expected_skills
        )

        # ----------------------------------------------------
        # 5. RECHERCHE SEMANTIQUE MINILM
        # ----------------------------------------------------

        try:

            candidates = self._retrieve_skill_evidence(
                expected_skills,
                extracted_text
            )

        except Exception as error:

            raise UserError(
                "Erreur pendant la recherche sémantique MiniLM.\n"
                "Vérifiez que le modèle multilingue est installé "
                "et accessible par Odoo.\n"
                f"Détail : {str(error)}"
            ) from error

        # ----------------------------------------------------
        # 6. VALIDATION INTELLIGENTE QWEN3
        # ----------------------------------------------------

        try:

            llm_matches, llm_evidence = (
                self._validate_skills_with_llm(
                    expected_skills,
                    candidates,
                    extracted_text
                )
            )

        except UserError:

            raise

        except Exception as error:

            raise UserError(
                "Erreur pendant la validation intelligente Qwen3.\n"
                f"Détail : {str(error)}"
            ) from error

        # ----------------------------------------------------
        # 7. COMPETENCES RECONNUES
        # ----------------------------------------------------

        matched_skills = set(llm_matches)

        missing_skills = (
            set(expected_skills) - matched_skills
        )

        demonstrated_count = sum(
            item["status"] == "demonstrated"
            for item in llm_evidence.values()
        )

        mentioned_count = sum(
            item["status"] == "mention_only"
            for item in llm_evidence.values()
        )

        unconfirmed_count = sum(
            item["status"] in {"not_found", "needs_review"}
            for item in llm_evidence.values()
        )

        # ----------------------------------------------------
        # 8. CALCUL DE LA COUVERTURE DES PREUVES
        # ----------------------------------------------------

        total_expected = len(expected_skills)

        if total_expected:

            score = (
                demonstrated_count / total_expected
            ) * 100

        else:

            score = 0.0

        # ----------------------------------------------------
        # 9. GENERATION DES PREUVES
        # ----------------------------------------------------

        evidence_lines = []

        for skill in expected_skills:

            item = llm_evidence[skill]

            if skill in exact_matches and item["status"] != "demonstrated":
                item["reason"] += (
                    " Le nom exact de la compétence apparaît dans le CV, "
                    "mais cette mention seule ne démontre pas sa pratique."
                )

            evidence_lines.append(
                f"{skill} — {item['status']}.\n"
                f"Analyse : {item['reason']}\n"
                f"Extrait vérifié : {item['excerpt'] or 'Aucun.'}"
            )

        evidence_report = self._build_evidence_report(
            expected_skills,
            llm_evidence
        )

        # ----------------------------------------------------
        # 10. PREPARATION DU RESULTAT
        # ----------------------------------------------------

        return ({
            "talentmatch_cv_text": extracted_text,
            "talentmatch_detected_skills": "\n".join(
                sorted(matched_skills)
            ),
            "talentmatch_missing_skills": "\n".join(
                sorted(missing_skills)
            ),
            "talentmatch_evidence": "\n\n".join(evidence_lines),
            "talentmatch_evidence_report": evidence_report,
            "talentmatch_total_skills": total_expected,
            "talentmatch_demonstrated_count": demonstrated_count,
            "talentmatch_mentioned_count": mentioned_count,
            "talentmatch_unconfirmed_count": unconfirmed_count,
            "talentmatch_score": round(score, 2),
        }, llm_evidence)
