from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class TalentMatchAnalysis(models.Model):
    _name = "talentmatch.analysis"
    _description = "Historique des analyses TalentMatch"
    _order = "create_date desc, id desc"

    applicant_id = fields.Many2one(
        "hr.applicant",
        string="Candidature",
        required=True,
        index=True,
        ondelete="cascade",
        readonly=True,
    )
    job_id = fields.Many2one(
        "hr.job",
        string="Offre analysée",
        readonly=True,
        index=True,
    )
    expected_skill_names = fields.Text(
        string="Compétences attendues à l'analyse",
        readonly=True,
    )
    cv_attachment_id = fields.Many2one(
        "ir.attachment",
        string="CV analysé",
        readonly=True,
        ondelete="set null",
    )
    cv_attachment_write_date = fields.Datetime(
        string="Dernière modification du CV analysé",
        readonly=True,
    )
    cv_attachment_checksum = fields.Char(
        string="Empreinte du contenu du CV analysé",
        readonly=True,
    )
    requested_by = fields.Many2one(
        "res.users",
        string="Demandée par",
        required=True,
        readonly=True,
    )
    state = fields.Selection(
        [
            ("analyzing", "En cours"),
            ("analyzed", "Terminée"),
            ("error", "Échec"),
        ],
        required=True,
        default="analyzing",
        index=True,
        readonly=True,
    )
    started_at = fields.Datetime(required=True, default=fields.Datetime.now, readonly=True)
    completed_at = fields.Datetime(readonly=True)
    duration_seconds = fields.Float(readonly=True)
    embedding_model = fields.Char(readonly=True)
    llm_model = fields.Char(readonly=True)
    result_json = fields.Text(readonly=True)
    error_detail = fields.Text(readonly=True)
    review_ids = fields.One2many(
        "talentmatch.skill.review",
        "analysis_id",
        string="Revue des compétences",
    )

    @api.model_create_multi
    def create(self, values_list):
        if not self.env.su:
            raise AccessError(
                "Les tentatives d'analyse doivent être créées par TalentMatch."
            )
        return super().create(values_list)

    def write(self, values):
        if not self.env.su:
            raise AccessError("L'historique d'analyse ne peut pas être modifié.")
        return super().write(values)

    def unlink(self):
        raise UserError("L'historique d'analyse ne peut pas être supprimé.")

    def action_open_applicant(self):
        self.ensure_one()
        if not self.env.user.has_group(
            "hr_recruitment.group_hr_recruitment_user"
        ):
            raise AccessError(
                "L'accès aux candidatures TalentMatch est réservé aux "
                "responsables du recrutement."
            )
        return {
            "type": "ir.actions.act_window",
            "res_model": "hr.applicant",
            "res_id": self.applicant_id.id,
            "view_mode": "form",
            "target": "current",
        }


class TalentMatchSkillReview(models.Model):
    _name = "talentmatch.skill.review"
    _description = "Verdict humain d'une compétence TalentMatch"
    _order = "id"
    _rec_name = "skill_name"

    analysis_id = fields.Many2one(
        "talentmatch.analysis",
        required=True,
        index=True,
        ondelete="cascade",
    )
    applicant_id = fields.Many2one(
        related="analysis_id.applicant_id",
        store=True,
        index=True,
        readonly=True,
    )
    skill_name = fields.Char(required=True, readonly=True, index=True)
    ai_status = fields.Selection(
        [
            ("demonstrated", "Démontrée"),
            ("mention_only", "Mention seule"),
            ("not_found", "Non repérée"),
            ("needs_review", "À vérifier"),
        ],
        required=True,
        readonly=True,
    )
    ai_evidence = fields.Text(readonly=True)
    ai_reason = fields.Text(readonly=True)
    human_status = fields.Selection(
        [
            ("demonstrated", "Démontrée"),
            ("mention_only", "Mention seule"),
            ("not_found", "Non repérée"),
        ],
        string="Verdict du recruteur",
    )
    review_comment = fields.Text(string="Commentaire")
    reviewed_by = fields.Many2one("res.users", readonly=True)
    reviewed_at = fields.Datetime(readonly=True)
    audit_ids = fields.One2many(
        "talentmatch.review.audit",
        "review_id",
        string="Historique des corrections",
    )

    _sql_constraints = [
        (
            "analysis_skill_unique",
            "unique(analysis_id, skill_name)",
            "Une compétence ne peut être évaluée qu'une fois par analyse.",
        ),
    ]

    def write(self, values):
        if set(values) - {"human_status", "review_comment"}:
            raise UserError(
                "Seuls le verdict et le commentaire humain peuvent être modifiés."
            )
        tracked = {"human_status", "review_comment"} & set(values)
        if tracked:
            for record in self:
                old_status = record.human_status or False
                old_comment = record.review_comment or False
                new_status = values.get("human_status", old_status) or False
                new_comment = values.get("review_comment", old_comment) or False
                if (old_status, old_comment) != (new_status, new_comment):
                    self.env["talentmatch.review.audit"].sudo().create({
                        "review_id": record.id,
                        "changed_by": self.env.user.id,
                        "changed_at": fields.Datetime.now(),
                        "previous_status": old_status,
                        "new_status": new_status,
                        "previous_comment": old_comment,
                        "new_comment": new_comment,
                    })
                    values = dict(values)
                    values.update({
                        "reviewed_by": self.env.user.id,
                        "reviewed_at": fields.Datetime.now(),
                    })
        return super().write(values)

    @api.model_create_multi
    def create(self, values_list):
        if not self.env.su:
            raise AccessError(
                "Les lignes de revue sont créées lors de l'analyse TalentMatch."
            )
        return super().create(values_list)


class TalentMatchReviewAudit(models.Model):
    _name = "talentmatch.review.audit"
    _description = "Historique immuable des corrections TalentMatch"
    _order = "create_date desc, id desc"

    review_id = fields.Many2one(
        "talentmatch.skill.review",
        required=True,
        index=True,
        ondelete="cascade",
    )
    changed_by = fields.Many2one(
        "res.users",
        required=True,
        default=lambda self: self.env.user,
        readonly=True,
    )
    changed_at = fields.Datetime(
        required=True,
        default=fields.Datetime.now,
        readonly=True,
    )
    previous_status = fields.Selection(
        [
            ("demonstrated", "Démontrée"),
            ("mention_only", "Mention seule"),
            ("not_found", "Non repérée"),
        ],
        readonly=True,
    )
    new_status = fields.Selection(
        [
            ("demonstrated", "Démontrée"),
            ("mention_only", "Mention seule"),
            ("not_found", "Non repérée"),
        ],
        readonly=True,
    )
    previous_comment = fields.Text(readonly=True)
    new_comment = fields.Text(readonly=True)

    def write(self, values):
        raise UserError("L'historique des corrections est immuable.")

    def unlink(self):
        raise UserError("L'historique des corrections ne peut pas être supprimé.")

    @api.model_create_multi
    def create(self, values_list):
        return super().create(values_list)
