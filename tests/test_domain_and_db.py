from app.db.database import connect
from app.db.repository import Repository
from app.domain.enums import CaseStatus, UserRole
from app.domain.models import CaseRecord, Project, VariationDraft
from app.domain.transitions import can_perform, can_transition


def test_case_statuses_match_lifecycle_contract():
    assert {status.value for status in CaseStatus} == {"RECEIVED", "NEEDS_INFO", "UNDER_REVIEW", "PM_APPROVAL", "SUBMITTED", "AWAITING_CLIENT", "CLOSED"}


def test_received_case_allows_needs_info_transition():
    assert can_transition(CaseStatus.RECEIVED, CaseStatus.NEEDS_INFO)
    assert not can_transition(CaseStatus.RECEIVED, CaseStatus.SUBMITTED)


def test_qs_can_review_but_pm_cannot():
    assert can_perform("qs_review", UserRole.QS)
    assert not can_perform("qs_review", UserRole.PM)


def test_constrained_models():
    case = CaseRecord(case_id="CASE-1", project_id="P-1")
    assert case.auto_round_count == 0
    try:
        CaseRecord(case_id="CASE-2", project_id="P-1", auto_round_count=4)
    except ValueError:
        pass
    else:
        raise AssertionError("round count constraint not enforced")


def test_repository_crud_and_draft_versions():
    repository = Repository(connect(":memory:"))
    repository.save_project(Project(project_id="P-1", name="Test"))
    repository.save_case(CaseRecord(case_id="CASE-1", project_id="P-1"))
    repository.save_draft(VariationDraft(draft_id="D-1", case_id="CASE-1", version=1, title="Draft", disclaimer="Decision support only"))
    repository.save_draft(VariationDraft(draft_id="D-2", case_id="CASE-1", version=2, title="Draft 2", disclaimer="Decision support only"))
    assert repository.get_project("P-1").name == "Test"
    assert repository.get_case("CASE-1").status == CaseStatus.RECEIVED
    assert [draft.version for draft in repository.list_drafts("CASE-1")] == [1, 2]
