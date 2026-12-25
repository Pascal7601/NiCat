import json
from io import StringIO

import pytest
from apps.academics.management.commands.audit_pilot import assess
from apps.academics.models import Unit
from apps.accounts.models import User
from apps.exams.models import ExamVersion
from apps.questions.models import ChoiceOption, QuestionRevision
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from rest_framework.test import APIClient


def audit(**kwargs):
    out = StringIO()
    call_command("audit_pilot", stdout=out, **kwargs)
    return json.loads(out.getvalue())


@pytest.mark.django_db
def test_prepare_and_review_all_three_pilots():
    assert audit()["shortfall"] == 150
    assert Unit.objects.count() == 0
    report = audit(prepare=True)
    assert audit(prepare=True) == report
    assert Unit.objects.count() == 3
    assert QuestionRevision.objects.count() == 36
    assert report["reviewed_unique"] == report["published_mocks"] == 0
    assert all(row["draft_versions"] == 1 for row in report["units"])
    assert report["explanations"]["meets_95_percent"] is None

    reviewer = User.objects.create_superuser("staff@example.test", "SyntheticTest!42")
    kwargs = {"publish": True, "reviewer_email": reviewer.email}
    call_command("seed_dsa_pilot", **kwargs)
    for unit in ["iap", "ecommerce"]:
        call_command("seed_subject_pilots", unit=unit, **kwargs)
    report = audit()
    assert report["published_mocks"] == 3
    assert report["reviewed_unique"] == 36 and report["shortfall"] == 114
    assert all(row["reviewed"] == 12 and not row["practice_prompts"] for row in report["units"])
    assert not report["practice_reviews"]
    assert reviewer.email not in json.dumps(report)
    client = APIClient()
    client.force_authenticate(user=User.objects.create_user("learner@example.test", "SyntheticTest!43"))
    assert client.get("/api/v1/exams/").data["count"] == 3
    for exam in ExamVersion.objects.all():
        response = client.post(f"/api/v1/exams/{exam.pk}/attempts/", format="json")
        assert response.status_code == 201 and len(response.data["questions"]) == 12


@pytest.mark.django_db
@override_settings(SETTINGS_MODULE="config.settings.compose")
def test_legacy_import_order_and_changed_dsa_key():
    call_command("seed_dsa_pilot")
    audit(prepare=True)
    assert Unit.objects.count() == 3
    reviewer = User.objects.create_superuser("staff@example.test", "SyntheticTest!42")
    call_command("seed_local_practice", reviewer_email=reviewer.email)
    report = audit()
    assert report["reviewed_unique"] == len(report["practice_reviews"]) == 2
    assert report["explanations"]["unchecked"] == 2
    ChoiceOption.objects.filter(revision__question__topic__unit__slug="mmu-bbit-dsa",
                                revision__status="draft", is_correct=True).update(is_correct=False)
    with pytest.raises(CommandError, match="differs"):
        call_command("seed_dsa_pilot", publish=True, reviewer_email=reviewer.email)
    assert not ExamVersion.objects.filter(is_published=True).exists()


@pytest.mark.parametrize(("count", "expected"), [(19, True), (18, False)])
def test_manual_explanation_threshold_and_stale_reviews(tmp_path, count, expected):
    report = {"practice_reviews": {str(i): None for i in range(20)}}
    path = tmp_path / "review.json"
    path.write_text(json.dumps({"practice_reviews": {str(i): i < count for i in range(20)}}))
    assess(report, path)
    assert report["explanations"]["meets_95_percent"] is expected
    report["practice_reviews"]["new"] = None
    with pytest.raises(CommandError, match="changed"):
        assess(report, path)


@pytest.mark.django_db
def test_old_duplicate_units_do_not_block_compose_or_inflate_inventory():
    call_command("seed_pilot_catalogue")
    Unit.objects.create(title="Data Structures and Algorithms", slug="mmu-bbit-dsa")
    call_command("seed_pilot_catalogue")
    with pytest.raises(CommandError, match="Conflicting pilot units"):
        audit(prepare=True)
    assert not ExamVersion.objects.exists()
