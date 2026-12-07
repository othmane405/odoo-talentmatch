{
    "name": "TalentMatch",
    "version": "1.2.0",
    "category": "Human Resources/Recruitment",
    "summary": "Analyse explicable des preuves de compétences dans les CV",
    "depends": ["hr_recruitment", "hr_recruitment_skills"],
    "external_dependencies": {
        "python": ["sentence_transformers", "PyPDF2", "torch"],
    },
    "data": [
        "security/ir.access.csv",
        "views/talentmatch_applicant_views.xml",
        "views/talentmatch_dashboard_views.xml",
        "views/talentmatch_history_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "talentmatch/static/src/js/talentmatch_dashboard.js",
            "talentmatch/static/src/xml/talentmatch_dashboard.xml",
            "talentmatch/static/src/scss/talentmatch_dashboard.scss",
        ],
    },
    "installable": True,
    "application": True,
    "license": "LGPL-3",
}