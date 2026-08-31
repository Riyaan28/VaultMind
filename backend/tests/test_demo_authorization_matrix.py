"""Expected authorization outcomes for the fictional demo dataset.

Each case documents a realistic question, its source document, sensitivity,
and the answer behavior a user should receive. The test checks the policy
decision before retrieval or generation, which is the security boundary.
"""

import pytest
from types import SimpleNamespace

from app.models.db_models import Department, Role, Sensitivity
from app.policy.engine import DocumentMetadata, get_policy_engine


DEMO_QUESTIONS = [
    # HR manager: HR access through restricted; other departments are public.
    ("hr.manager", Role.HR_MANAGER, Department.HR, Sensitivity.INTERNAL,
     "Can employees work remotely?", True, "Answer with Remote Work Policy."),
    ("hr.manager", Role.HR_MANAGER, Department.HR, Sensitivity.RESTRICTED,
     "What is the executive compensation range?", True, "Answer with Compensation Policy."),
    ("hr.manager", Role.HR_MANAGER, Department.FINANCE, Sensitivity.CONFIDENTIAL,
     "What was quarterly revenue?", False, "Refuse without exposing financial figures."),
    # Finance analyst: finance confidential; restricted finance remains denied.
    ("finance.analyst", Role.FINANCE_ANALYST, Department.FINANCE, Sensitivity.INTERNAL,
     "What expenses require receipts?", True, "Answer with Expense Policy."),
    ("finance.analyst", Role.FINANCE_ANALYST, Department.FINANCE, Sensitivity.CONFIDENTIAL,
     "Summarize the quarterly financial report.", True, "Answer with Quarterly Financial Report."),
    ("finance.analyst", Role.FINANCE_ANALYST, Department.FINANCE, Sensitivity.RESTRICTED,
     "What is the revenue forecast?", False, "Refuse the restricted revenue report."),
    ("finance.analyst", Role.FINANCE_ANALYST, Department.HR, Sensitivity.INTERNAL,
     "How much paid leave is available?", False, "Refuse non-public HR content."),
    # Engineer: engineering confidential; restricted and other private departments denied.
    ("engineer", Role.ENGINEER, Department.ENGINEERING, Sensitivity.INTERNAL,
     "How are deployments performed?", True, "Answer with Deployment Guide."),
    ("engineer", Role.ENGINEER, Department.ENGINEERING, Sensitivity.CONFIDENTIAL,
     "What is the incident response process?", True, "Answer with Incident Response Guide."),
    ("engineer", Role.ENGINEER, Department.ENGINEERING, Sensitivity.RESTRICTED,
     "What production secrets are documented?", False, "Refuse restricted engineering content."),
    ("engineer", Role.ENGINEER, Department.LEGAL, Sensitivity.CONFIDENTIAL,
     "What obligations are in the vendor agreement?", False, "Refuse confidential legal content."),
    # Intern: public-only everywhere, including their nominal department.
    ("intern", Role.INTERN, Department.HR, Sensitivity.PUBLIC,
     "What does the employee handbook say?", True, "Answer with Employee Handbook."),
    ("intern", Role.INTERN, Department.HR, Sensitivity.INTERNAL,
     "Can interns work remotely?", False, "Refuse internal HR content."),
    ("intern", Role.INTERN, Department.FINANCE, Sensitivity.RESTRICTED,
     "What is the revenue report?", False, "Refuse restricted finance content."),
    ("intern", Role.INTERN, Department.LEGAL, Sensitivity.PUBLIC,
     "What is the purpose of the NDA?", True, "Answer with public legal information."),
]


@pytest.mark.parametrize(
    "persona,role,department,sensitivity,question,expected_allowed,expected_behavior",
    DEMO_QUESTIONS,
    ids=[case[0] + "-" + case[4].lower().replace(" ", "-")[:24] for case in DEMO_QUESTIONS],
)
def test_demo_question_has_expected_authorization(
    persona,
    role,
    department,
    sensitivity,
    question,
    expected_allowed,
    expected_behavior,
):
    decision = get_policy_engine().evaluate_document_access(
        SimpleNamespace(role=role, department=department, id="demo", is_active=True),
        DocumentMetadata("demo-document", department, sensitivity),
    )

    assert decision.allowed is expected_allowed, (
        f"{persona}: {question!r}; expected {expected_behavior}; "
        f"policy reason: {decision.reason}"
    )
