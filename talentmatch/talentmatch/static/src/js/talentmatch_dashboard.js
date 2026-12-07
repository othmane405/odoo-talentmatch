/** @odoo-module **/

import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const PAGE_SIZE = 500;
const MAX_RECORDS = 20000;

function getSavedTheme() {
    try {
        const theme = localStorage.getItem("talentmatch.theme");
        return theme === "dark" || theme === "light" ? theme : null;
    } catch (error) {
        console.warn("TalentMatch could not read the saved theme preference", error);
        return null;
    }
}

function saveTheme(theme) {
    try {
        localStorage.setItem("talentmatch.theme", theme);
    } catch (error) {
        console.warn("TalentMatch could not save the theme preference", error);
    }
}

function splitSkills(value) {
    return (value || "")
        .split(/\r?\n/)
        .map((skill) => skill.trim())
        .filter(Boolean);
}

function countSkills(applicants, field) {
    const counts = new Map();
    for (const applicant of applicants) {
        for (const skill of new Set(splitSkills(applicant[field]))) {
            counts.set(skill, (counts.get(skill) || 0) + 1);
        }
    }
    return [...counts.entries()]
        .map(([name, count]) => ({ name, count }))
        .sort((left, right) => right.count - left.count || left.name.localeCompare(right.name))
        .slice(0, 8);
}

export class TalentMatchDashboard extends Component {
    static template = "talentmatch.TalentMatchDashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        const savedTheme = getSavedTheme();
        const systemTheme = window.matchMedia("(prefers-color-scheme: dark)").matches
            ? "dark"
            : "light";
        this.state = proxy({
            loading: true,
            error: null,
            data: null,
            theme: savedTheme || systemTheme,
        });
        if (savedTheme) {
            document.documentElement.dataset.talentmatchTheme = savedTheme;
        }
        onWillStart(() => this.load());
    }

    async readAll(model, domain, fields, order) {
        const records = [];
        for (let offset = 0; offset < MAX_RECORDS; offset += PAGE_SIZE) {
            const page = await this.orm.searchRead(model, domain, fields, {
                limit: PAGE_SIZE,
                offset,
                order,
            });
            records.push(...page);
            if (page.length < PAGE_SIZE) {
                return records;
            }
        }
        throw new Error(
            `La limite de ${MAX_RECORDS} enregistrements a été atteinte; ` +
                "les indicateurs ne seraient pas complets."
        );
    }

    async load() {
        this.state.loading = true;
        this.state.error = null;
        try {
            const [applicants, jobs] = await Promise.all([
                this.readAll(
                    "hr.applicant",
                    [],
                    [
                        "partner_name",
                        "email_from",
                        "job_id",
                        "stage_id",
                        "talentmatch_score",
                        "talentmatch_total_skills",
                        "talentmatch_demonstrated_count",
                        "talentmatch_mentioned_count",
                        "talentmatch_unconfirmed_count",
                        "talentmatch_analysis_state",
                        "talentmatch_analysis_is_stale",
                        "talentmatch_detected_skills",
                        "talentmatch_missing_skills",
                        "talentmatch_analysis_date",
                        "talentmatch_current_analysis_id",
                    ],
                    "id desc"
                ),
                this.readAll("hr.job", [["active", "=", true]], ["name"], "name"),
            ]);

            const applicantIds = applicants.map((applicant) => applicant.id);
            const [attachments, history] = applicantIds.length
                ? await Promise.all([
                      this.readAll(
                          "ir.attachment",
                          [
                              ["res_model", "=", "hr.applicant"],
                              ["res_id", "in", applicantIds],
                              ["mimetype", "=", "application/pdf"],
                          ],
                          ["res_id"],
                          "id desc"
                      ),
                      this.orm.searchRead(
                          "talentmatch.analysis",
                          [["applicant_id", "in", applicantIds]],
                          [
                              "applicant_id",
                              "job_id",
                              "state",
                              "started_at",
                              "completed_at",
                              "duration_seconds",
                              "llm_model",
                              "error_detail",
                          ],
                          { limit: 12, order: "started_at desc, id desc" }
                      ),
                  ])
                : [[], []];

            const current = applicants.filter(
                (applicant) =>
                    applicant.talentmatch_analysis_state === "analyzed" &&
                    !applicant.talentmatch_analysis_is_stale
            );
            const scored = current.filter(
                (applicant) => applicant.talentmatch_total_skills > 0
            );
            const byJob = new Map();
            for (const applicant of applicants) {
                const jobName = applicant.job_id?.[1] || "Offre non définie";
                byJob.set(jobName, (byJob.get(jobName) || 0) + 1);
            }
            const scoreBands = [
                { label: "0–24 %", min: 0, max: 25, count: 0 },
                { label: "25–49 %", min: 25, max: 50, count: 0 },
                { label: "50–74 %", min: 50, max: 75, count: 0 },
                { label: "75–100 %", min: 75, max: 101, count: 0 },
            ];
            for (const applicant of scored) {
                const band = scoreBands.find(
                    (item) =>
                        applicant.talentmatch_score >= item.min &&
                        applicant.talentmatch_score < item.max
                );
                if (band) {
                    band.count++;
                }
            }
            const maxJobCount = Math.max(1, ...byJob.values());
            const maxBandCount = Math.max(
                1,
                ...scoreBands.map((band) => band.count)
            );
            const jobDistribution = [...byJob.entries()]
                .map(([name, count]) => ({
                    name,
                    count,
                    width: Math.round((count / maxJobCount) * 100),
                }))
                .sort((left, right) => right.count - left.count || left.name.localeCompare(right.name));

            this.state.data = {
                applicantCount: applicants.length,
                jobCount: jobs.length,
                pdfCount: new Set(attachments.map((attachment) => attachment.res_id)).size,
                currentAnalysisCount: scored.length,
                staleCount: applicants.filter(
                    (applicant) => applicant.talentmatch_analysis_is_stale
                ).length,
                pendingCount: applicants.filter(
                    (applicant) =>
                        applicant.talentmatch_analysis_state === "not_analyzed"
                ).length,
                analyzingCount: applicants.filter(
                    (applicant) =>
                        applicant.talentmatch_analysis_state === "analyzing"
                ).length,
                errorCount: applicants.filter(
                    (applicant) => applicant.talentmatch_analysis_state === "error"
                ).length,
                averageScore: scored.length
                    ? scored.reduce(
                          (total, applicant) =>
                              total + applicant.talentmatch_score,
                          0
                      ) / scored.length
                    : null,
                scoreBands: scoreBands.map((band) => ({
                    ...band,
                    width: Math.round((band.count / maxBandCount) * 100),
                })),
                jobDistribution,
                topCandidates: [...scored]
                    .sort(
                        (left, right) =>
                            right.talentmatch_score - left.talentmatch_score ||
                            left.partner_name.localeCompare(right.partner_name)
                    )
                    .slice(0, 5),
                lowCandidates: scored
                    .filter((applicant) => applicant.talentmatch_score < 50)
                    .sort(
                        (left, right) =>
                            left.talentmatch_score - right.talentmatch_score
                    )
                    .slice(0, 5),
                demonstratedSkills: countSkills(
                    scored,
                    "talentmatch_detected_skills"
                ),
                skillsToReview: countSkills(scored, "talentmatch_missing_skills"),
                history,
            };
        } catch (error) {
            console.error("TalentMatch dashboard could not load its data", error);
            this.state.error = error.message || String(error);
            this.state.data = null;
        } finally {
            this.state.loading = false;
        }
    }

    openApplicants() {
        return this.action.doAction("talentmatch.action_talentmatch_dashboard");
    }

    openHistory() {
        return this.action.doAction("talentmatch.action_talentmatch_history");
    }

    toggleTheme() {
        this.state.theme = this.state.theme === "dark" ? "light" : "dark";
        document.documentElement.dataset.talentmatchTheme = this.state.theme;
        saveTheme(this.state.theme);
    }

    formatScore(value) {
        return `${Number(value || 0).toFixed(1)} %`;
    }

    formatDate(value) {
        if (!value) {
            return "—";
        }
        return new Intl.DateTimeFormat(undefined, {
            dateStyle: "medium",
            timeStyle: "short",
        }).format(new Date(`${value.replace(" ", "T")}Z`));
    }
}

registry.category("actions").add("talentmatch_dashboard", TalentMatchDashboard);

class TalentMatchScoreRing extends Component {
    static template = "talentmatch.TalentMatchScoreRing";
    props = useProps(standardFieldProps);

    get score() {
        const value = Number(this.props.record.data[this.props.name]);
        return Number.isFinite(value) ? Math.min(100, Math.max(0, value)) : 0;
    }

    get formattedScore() {
        return `${this.score.toFixed(1)}%`;
    }
}

registry.category("fields").add("talentmatch_score_ring", {
    component: TalentMatchScoreRing,
    displayName: "TalentMatch score ring",
    supportedTypes: ["float"],
});
