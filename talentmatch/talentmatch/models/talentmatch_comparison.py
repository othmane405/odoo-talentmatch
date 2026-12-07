import html
import json

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


_TALENTMATCH_ACCESS_GROUP = "hr_recruitment.group_hr_recruitment_user"


def _check_talentmatch_access(env):
    if not env.user.has_group(_TALENTMATCH_ACCESS_GROUP):
        raise AccessError(
            "La comparaison TalentMatch est réservée aux responsables du recrutement."
        )


class TalentMatchComparisonWizard(models.TransientModel):
    _name = "talentmatch.comparison.wizard"
    _description = "Comparaison explicable des candidatures"

    applicant_ids = fields.Many2many(
        "hr.applicant",
        string="Candidatures",
        required=True,
    )
    job_id = fields.Many2one("hr.job", readonly=True)
    comparison_html = fields.Html(
        string="Comparaison des preuves",
        compute="_compute_comparison_html",
        sanitize=True,
    )

    @api.model
    def default_get(self, field_names):
        _check_talentmatch_access(self.env)
        values = super().default_get(field_names)
        applicant_ids = self.env.context.get("active_ids", [])
        applicants = self.env["hr.applicant"].browse(applicant_ids).exists()
        if applicants and len(applicants.mapped("job_id")) == 1:
            values["applicant_ids"] = [(6, 0, applicants.ids)]
            values["job_id"] = applicants.job_id.id
        return values

    @api.depends(
        "applicant_ids",
        "applicant_ids.talentmatch_last_successful_analysis_id",
        "applicant_ids.talentmatch_analysis_is_stale",
    )
    def _compute_comparison_html(self):
        labels = {
            "demonstrated": "Démontrée",
            "mention_only": "Mention seule",
            "not_found": "Non repérée",
            "needs_review": "À vérifier",
        }
        for wizard in self:
            if not wizard.applicant_ids:
                wizard.comparison_html = (
                    "<div class='o_talentmatch_comparison'>"
                    "<p>Sélectionnez au moins deux candidatures analysées.</p></div>"
                )
                continue
            if len(wizard.applicant_ids) < 2:
                wizard.comparison_html = (
                    "<div class='o_talentmatch_comparison'>"
                    "<p>Sélectionnez au moins deux candidatures analysées.</p></div>"
                )
                continue
            if len(wizard.applicant_ids.mapped("job_id")) != 1:
                raise UserError(
                    "La comparaison est limitée aux candidatures de la même offre."
                )
            rows = {}
            for applicant in wizard.applicant_ids:
                analysis = applicant.talentmatch_last_successful_analysis_id
                if not analysis or analysis.state != "analyzed":
                    raise UserError(
                        "Chaque candidature doit avoir une analyse réussie "
                        "avant la comparaison."
                    )
                if applicant.talentmatch_analysis_is_stale:
                    raise UserError(
                        "Une analyse n'est plus à jour avec le CV, l'offre ou "
                        "les compétences attendues."
                    )
                current_skills = sorted(set(
                    name.strip()
                    for name in applicant.job_id.job_skill_ids.mapped(
                        "skill_id.name"
                    )
                    if name and name.strip()
                ))
                try:
                    analyzed_skills = json.loads(
                        analysis.expected_skill_names or "[]"
                    )
                except (TypeError, ValueError) as error:
                    raise UserError(
                        "La liste de compétences de l'analyse est illisible."
                    ) from error
                if (
                    analysis.job_id != applicant.job_id
                    or analyzed_skills != current_skills
                ):
                    raise UserError(
                        "Une analyse ne correspond plus à l'offre ou aux "
                        "compétences actuelles. Relancez-la avant comparaison."
                    )
                try:
                    snapshot = json.loads(analysis.result_json or "{}")
                except (TypeError, ValueError) as error:
                    raise UserError(
                        "L'historique d'une analyse est illisible."
                    ) from error
                for skill, result in snapshot.get("skills", {}).items():
                    rows.setdefault(skill, {})[applicant.id] = result

            headers = "".join(
                f"<th scope='col'>{html.escape(applicant.display_name or '')}"
                f"<br/><small>{applicant.talentmatch_score:.2f}% preuves fortes</small></th>"
                for applicant in wizard.applicant_ids
            )
            table_rows = []
            for skill in sorted(rows, key=str.casefold):
                cells = []
                for applicant in wizard.applicant_ids:
                    result = rows[skill].get(applicant.id)
                    if not result:
                        cells.append("<td>Non évaluée</td>")
                        continue
                    status = labels.get(result.get("status"), "À vérifier")
                    excerpt = html.escape(result.get("excerpt") or "")
                    cells.append(
                        "<td>"
                        f"<strong>{status}</strong>"
                        + (f"<blockquote>{excerpt}</blockquote>" if excerpt else "")
                        + "</td>"
                    )
                table_rows.append(
                    f"<tr><th scope='row'>{html.escape(skill)}</th>"
                    + "".join(cells)
                    + "</tr>"
                )
            wizard.comparison_html = (
                "<div class='o_talentmatch_comparison'>"
                "<div class='o_talentmatch_comparison_notice'>"
                "Comparaison factuelle des preuves, sans classement automatique "
                "ni recommandation de recrutement.</div>"
                "<div class='table-responsive'><table "
                "class='table table-hover table-sm o_talentmatch_comparison_table'><thead><tr>"
                f"<th scope='col'>Compétence</th>{headers}</tr></thead><tbody>"
                + "".join(table_rows)
                + "</tbody></table></div></div>"
            )

    def action_refresh_comparison(self):
        self.ensure_one()
        _check_talentmatch_access(self.env)
        applicants = self.applicant_ids
        if len(applicants) < 2:
            raise UserError("Sélectionnez au moins deux candidatures.")
        if len(applicants.mapped("job_id")) != 1:
            raise UserError(
                "La comparaison est limitée aux candidatures de la même offre."
            )
        if any(
            not applicant.talentmatch_last_successful_analysis_id
            or applicant.talentmatch_last_successful_analysis_id.state != "analyzed"
            or applicant.talentmatch_analysis_is_stale
            for applicant in applicants
        ):
            raise UserError(
                "Toutes les candidatures doivent avoir une analyse réussie et "
                "à jour."
            )
        self.job_id = applicants.job_id
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "current",
        }
