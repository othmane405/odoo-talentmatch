import json
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo import api, fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TalentMatchAnalysisTests(TransactionCase):
    def setUp(self):
        super().setUp()
        self.applicant = self.env["hr.applicant"].create({
            "partner_name": "TalentMatch test candidate",
        })

    def test_failed_attempt_keeps_last_successful_result(self):
        previous_date = fields.Datetime.to_datetime("2025-01-01 10:00:00")
        previous_analysis = self.env["talentmatch.analysis"].sudo().create({
            "applicant_id": self.applicant.id,
            "requested_by": self.env.user.id,
            "state": "analyzed",
        })
        self.applicant.write({
            "talentmatch_score": 66.67,
            "talentmatch_detected_skills": "Python",
            "talentmatch_analysis_date": previous_date,
            "talentmatch_analysis_state": "analyzed",
            "talentmatch_last_successful_analysis_id": previous_analysis.id,
        })
        with patch.object(
            type(self.applicant),
            "_run_cv_analysis",
            side_effect=UserError("Simulated Ollama timeout"),
        ):
            result = self.applicant.action_analyze_cv()

        self.assertEqual(result["tag"], "display_notification")
        self.assertEqual(self.applicant.talentmatch_analysis_state, "error")
        self.assertEqual(self.applicant.talentmatch_score, 66.67)
        self.assertEqual(
            self.applicant.talentmatch_detected_skills,
            "Python",
        )
        self.assertEqual(
            self.applicant.talentmatch_analysis_date,
            previous_date,
        )
        self.assertEqual(
            self.applicant.talentmatch_last_successful_analysis_id,
            previous_analysis,
        )
        self.assertEqual(
            self.applicant.talentmatch_current_analysis_id.state,
            "error",
        )

    def test_success_commits_result_and_skill_review_snapshot(self):
        result_values = {
            "talentmatch_cv_text": "Used Python to clean data.",
            "talentmatch_detected_skills": "Python",
            "talentmatch_missing_skills": "",
            "talentmatch_evidence": "Python — demonstrated.",
            "talentmatch_evidence_report": "<p>Verified</p>",
            "talentmatch_total_skills": 1,
            "talentmatch_demonstrated_count": 1,
            "talentmatch_mentioned_count": 0,
            "talentmatch_unconfirmed_count": 0,
            "talentmatch_score": 100.0,
        }
        skill_results = {
            "Python": {
                "status": "demonstrated",
                "reason": "A concrete action is described.",
                "excerpt": "Used Python to clean data.",
                "method": "Qwen3:8b",
                "semantic_similarity": 72.0,
            }
        }
        with patch.object(
            type(self.applicant),
            "_run_cv_analysis",
            return_value=(result_values, skill_results),
        ):
            self.applicant.action_analyze_cv()

        analysis = self.applicant.talentmatch_current_analysis_id
        self.assertEqual(analysis.state, "analyzed")
        self.assertEqual(
            self.applicant.talentmatch_last_successful_analysis_id,
            analysis,
        )
        self.assertEqual(self.applicant.talentmatch_score, 100.0)
        self.assertEqual(analysis.review_ids.skill_name, "Python")
        self.assertEqual(analysis.review_ids.ai_status, "demonstrated")

    def test_human_verdict_is_separate_and_audited(self):
        result_values = {
            "talentmatch_cv_text": "Used Python.",
            "talentmatch_detected_skills": "Python",
            "talentmatch_missing_skills": "",
            "talentmatch_evidence": "Python — demonstrated.",
            "talentmatch_evidence_report": "<p>Verified</p>",
            "talentmatch_total_skills": 1,
            "talentmatch_demonstrated_count": 1,
            "talentmatch_mentioned_count": 0,
            "talentmatch_unconfirmed_count": 0,
            "talentmatch_score": 100.0,
        }
        skill_results = {
            "Python": {
                "status": "demonstrated",
                "reason": "A concrete action is described.",
                "excerpt": "Used Python.",
                "method": "Qwen3:8b",
                "semantic_similarity": 72.0,
                "passage_numbers": [1],
            }
        }
        with patch.object(
            type(self.applicant),
            "_run_cv_analysis",
            return_value=(result_values, skill_results),
        ):
            self.applicant.action_analyze_cv()

        review = self.applicant.talentmatch_current_analysis_id.review_ids
        review.write({
            "human_status": "mention_only",
            "review_comment": "Le CV ne décrit pas assez la mise en pratique.",
        })
        self.assertEqual(review.ai_status, "demonstrated")
        self.assertEqual(review.human_status, "mention_only")
        self.assertEqual(len(review.audit_ids), 1)
        self.assertEqual(review.audit_ids.new_status, "mention_only")
        with self.assertRaisesRegex(UserError, "Seuls le verdict"):
            review.write({"ai_status": "not_found"})

    def test_advisory_lock_blocks_a_separate_database_session(self):
        with self.env.registry.cursor() as setup_cursor:
            setup_env = api.Environment(
                setup_cursor,
                self.env.uid,
                dict(self.env.context),
            )
            persistent_applicant = setup_env["hr.applicant"].create({
                "partner_name": "TalentMatch concurrent candidate",
            })
            persistent_applicant_id = persistent_applicant.id
            setup_cursor.commit()

        try:
            lock_key = (0x544D4154 << 32) | persistent_applicant_id
            with self.env.registry.cursor() as first_cursor:
                first_cursor.execute(
                    "SELECT pg_try_advisory_xact_lock(%s)",
                    (lock_key,),
                )
                self.assertTrue(
                    first_cursor.fetchone()[0],
                    "The first PostgreSQL session must acquire the lock.",
                )

                with self.env.registry.cursor() as second_cursor:
                    second_env = api.Environment(
                        second_cursor,
                        self.env.uid,
                        dict(self.env.context),
                    )
                    applicant = second_env["hr.applicant"].browse(
                        persistent_applicant_id
                    )
                    with patch.object(
                        type(applicant),
                        "_run_cv_analysis",
                    ) as run_engine:
                        run_engine.side_effect = AssertionError(
                            "The second session must be rejected before the engine."
                        )
                        with self.assertRaisesRegex(UserError, "déjà en cours"):
                            applicant.action_analyze_cv()
                        run_engine.assert_not_called()
        finally:
            with self.env.registry.cursor() as cleanup_cursor:
                cleanup_env = api.Environment(
                    cleanup_cursor,
                    self.env.uid,
                    dict(self.env.context),
                )
                cleanup_env["hr.applicant"].browse(
                    persistent_applicant_id
                ).exists().unlink()
                cleanup_cursor.commit()

    def test_unverifiable_llm_quote_is_not_accepted(self):
        candidate = "J'ai nettoyé des données avec Python."
        response = {
            "results": [{
                "skill": "Python",
                "status": "demonstrated",
                "evidence": "Python a dirigé une équipe.",
                "reason": "Une action est décrite.",
            }]
        }
        with patch.object(
            type(self.applicant),
            "_call_ollama",
            return_value=response,
        ):
            matches, evidence = self.applicant._validate_skills_with_llm(
                ["Python"],
                {"Python": [{"text": candidate, "similarity": 70.0}]},
                candidate,
            )
        self.assertEqual(matches, [])
        self.assertEqual(evidence["Python"]["status"], "needs_review")
        self.assertFalse(evidence["Python"]["excerpt"])

    def test_incomplete_llm_response_is_rejected(self):
        with patch.object(
            type(self.applicant),
            "_call_ollama",
            return_value={"results": []},
        ):
            with self.assertRaisesRegex(UserError, "n'a pas évalué"):
                self.applicant._validate_skills_with_llm(
                    ["Python"],
                    {"Python": []},
                    "Texte synthétique.",
                )

    def test_comparison_escapes_candidate_evidence(self):
        job = self.env["hr.job"].create({"name": "TalentMatch demo"})
        first = self.applicant
        second = self.env["hr.applicant"].create({
            "partner_name": "Second synthetic candidate",
            "job_id": job.id,
        })
        first.write({"job_id": job.id})
        skill_type = self.env["hr.skill.type"].create({
            "name": "TalentMatch test skills",
            "skill_ids": [(0, 0, {"name": "Python"})],
            "skill_level_ids": [(0, 0, {
                "name": "Beginner",
                "level_progress": 0,
                "default_level": True,
            })],
        })
        skill = skill_type.skill_ids
        level = skill_type.skill_level_ids
        job.write({
            "job_skill_ids": [(0, 0, {
                "skill_type_id": skill_type.id,
                "skill_id": skill.id,
                "skill_level_id": level.id,
            })],
        })

        for applicant, excerpt in (
            (first, "<img src=x onerror=alert(1)>"),
            (second, "Used Python for data preparation."),
        ):
            analysis = self.env["talentmatch.analysis"].sudo().create({
                "applicant_id": applicant.id,
                "job_id": job.id,
                "expected_skill_names": json.dumps(["Python"]),
                "requested_by": self.env.user.id,
                "state": "analyzed",
                "result_json": json.dumps({
                    "skills": {
                        "Python": {
                            "status": "demonstrated",
                            "reason": "Synthetic evidence.",
                            "excerpt": excerpt,
                        }
                    }
                }),
            })
            applicant.write({
                "talentmatch_current_analysis_id": analysis.id,
                "talentmatch_last_successful_analysis_id": analysis.id,
                "talentmatch_score": 100.0,
                "talentmatch_total_skills": 1,
            })

        wizard = self.env["talentmatch.comparison.wizard"].create({
            "applicant_ids": [(6, 0, [first.id, second.id])],
            "job_id": job.id,
        })
        rendered = wizard.comparison_html
        self.assertIn("&lt;img", rendered)
        self.assertNotIn("<img", rendered)

    def test_analysis_is_stale_after_expected_skills_change(self):
        skill_type = self.env["hr.skill.type"].create({
            "name": "TalentMatch stale test skills",
            "skill_ids": [(0, 0, {"name": "Python"})],
            "skill_level_ids": [(0, 0, {
                "name": "Beginner",
                "level_progress": 0,
                "default_level": True,
            })],
        })
        job = self.env["hr.job"].create({
            "name": "TalentMatch stale test job",
            "job_skill_ids": [(0, 0, {
                "skill_type_id": skill_type.id,
                "skill_id": skill_type.skill_ids.id,
                "skill_level_id": skill_type.skill_level_ids.id,
            })],
        })
        analysis = self.env["talentmatch.analysis"].sudo().create({
            "applicant_id": self.applicant.id,
            "job_id": job.id,
            "expected_skill_names": json.dumps(["Python"]),
            "requested_by": self.env.user.id,
            "state": "analyzed",
        })
        self.applicant.write({
            "job_id": job.id,
            "talentmatch_total_skills": 1,
            "talentmatch_analysis_state": "analyzed",
            "talentmatch_last_successful_analysis_id": analysis.id,
        })
        self.assertFalse(self.applicant.talentmatch_analysis_is_stale)

        attachment = self.env["ir.attachment"].create({
            "name": "synthetic-cv.pdf",
            "type": "binary",
            "raw": b"%PDF-1.4 synthetic",
            "mimetype": "application/pdf",
            "res_model": "hr.applicant",
            "res_id": self.applicant.id,
        })
        self.assertTrue(self.applicant.talentmatch_analysis_is_stale)

        refreshed_analysis = self.env["talentmatch.analysis"].sudo().create({
            "applicant_id": self.applicant.id,
            "job_id": job.id,
            "expected_skill_names": json.dumps(["Python"]),
            "cv_attachment_id": attachment.id,
            "cv_attachment_write_date": attachment.write_date,
            "cv_attachment_checksum": attachment.checksum,
            "requested_by": self.env.user.id,
            "state": "analyzed",
        })
        self.applicant.write({
            "talentmatch_last_successful_analysis_id": refreshed_analysis.id,
        })
        self.assertFalse(self.applicant.talentmatch_analysis_is_stale)

        attachment.write({"name": "renamed-synthetic-cv.pdf"})
        self.assertFalse(self.applicant.talentmatch_analysis_is_stale)

        attachment.write({"raw": b"%PDF-1.4 changed synthetic content"})
        self.assertTrue(self.applicant.talentmatch_analysis_is_stale)

        skill_snapshot = self.env["talentmatch.analysis"].sudo().create({
            "applicant_id": self.applicant.id,
            "job_id": job.id,
            "expected_skill_names": json.dumps(["Python"]),
            "cv_attachment_id": attachment.id,
            "cv_attachment_write_date": attachment.write_date,
            "cv_attachment_checksum": attachment.checksum,
            "requested_by": self.env.user.id,
            "state": "analyzed",
        })
        self.applicant.talentmatch_last_successful_analysis_id = (
            skill_snapshot.id
        )
        self.assertFalse(self.applicant.talentmatch_analysis_is_stale)

        updated_type = self.env["hr.skill.type"].create({
            "name": "TalentMatch second test skills",
            "skill_ids": [(0, 0, {"name": "SQL"})],
            "skill_level_ids": [(0, 0, {
                "name": "Beginner",
                "level_progress": 0,
                "default_level": True,
            })],
        })
        job.write({
            "job_skill_ids": [(0, 0, {
                "skill_type_id": updated_type.id,
                "skill_id": updated_type.skill_ids.id,
                "skill_level_id": updated_type.skill_level_ids.id,
            })],
        })
        self.assertTrue(self.applicant.talentmatch_analysis_is_stale)
