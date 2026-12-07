from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    applicants = env["hr.applicant"].search([
        ("talentmatch_total_skills", ">", 0),
    ])
    applicants._compute_talentmatch_analysis_is_stale()
    env.flush_all()
