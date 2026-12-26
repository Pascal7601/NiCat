"""Sprint 14: private candidate generation, authorization, review and revocation."""
import pytest
from apps.academics.models import Topic
from apps.document_intake.models import DocumentSubmission
from apps.document_intake.services import process_one, review_document
from apps.question_generation.models import GeneratedQuestionCandidate, QuestionGenerationJob
from apps.question_generation.services import (
    GenerationConflict,
    authorize_external,
    process_job,
    queue_job,
    review_candidate,
)
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APIClient

from .test_document_intake import intake_fixture  # noqa: F401 - shared pytest fixture

BASE='/api/v1/question-generation/'


def client_for(user):
    client=APIClient()
    client.force_authenticate(user=user)
    return client


def grant(user, codename):
    user.user_permissions.add(Permission.objects.get(content_type__app_label='question_generation',codename=codename))


@pytest.fixture
def verified(intake,monkeypatch):
    owner, outsider, rights, academic, programme, unit, data, root=intake
    User=get_user_model()
    requester=User.objects.create_user(email='qgen-requester@example.test', password='GoodPass123!',is_staff=True)
    reviewer=User.objects.create_user(email='qgen-reviewer@example.test', password='GoodPass123!',is_staff=True)
    grant(requester,'request_question_generation')
    grant(reviewer,'review_question_candidate')
    grant(rights,'approve_external_question_ai')
    topic=Topic.objects.create(unit=unit,title='Translation in Computer Graphics')
    with override_settings(NICAT_DOCUMENT_PRIVATE_ROOT=root, NICAT_DOCUMENT_INTAKE_ENABLED=True):
        payload=('Coordinate translation adds horizontal and vertical offsets to a point in a Cartesian plane. '*10).encode()
        response=client_for(owner).post('/api/v1/document-intake/',{
            **data,'file':SimpleUploadedFile('graphics.txt',payload,content_type='text/plain')},format='multipart')
        assert response.status_code==201,response.data
        docid=response.data['id']
        monkeypatch.setattr('apps.document_intake.services.scan_with_clamav',lambda path:'clean')
        assert process_one(docid)=='ready'
        reason='Verified student authorship, educational permission and academic topic alignment.'
        review_document(document_id=docid,actor=rights,action='rights_clear',rationale=reason)
        review_document(document_id=docid,actor=academic,action='academic_approve',rationale=reason)
    doc=DocumentSubmission.objects.get(pk=docid)
    return owner,outsider,rights,academic,requester,reviewer,doc,topic,root


@pytest.mark.django_db
def test_mock_drafts_cannot_be_approved_and_no_question_bank_entry(verified):
    owner,outsider,rights,academic,requester,reviewer,doc,topic,root=verified
    with override_settings(NICAT_QUESTION_GENERATION_ENABLED=True,NICAT_QUESTION_AI_PROVIDER='mock',NICAT_DOCUMENT_PRIVATE_ROOT=root):
        assert client_for(outsider).get(BASE+'sources/').status_code==403
        response=client_for(requester).post(BASE+'jobs/',{'document_id':str(doc.pk),'topic_id':str(topic.pk),
             'count':2,'kind':'mixed','difficulty':'easy'},format='json')
        assert response.status_code==201,response.data
        jobid=response.data['id']
        assert process_job(jobid)=='complete'
        job=QuestionGenerationJob.objects.get(pk=jobid)
        assert job.candidates.count()==2
        candidate=job.candidates.first()
        assert 'mock_test_data' in candidate.validation_errors
        with pytest.raises(GenerationConflict,match='Mock'):
            review_candidate(candidate_id=candidate.pk,actor=reviewer,action='approve',note='Academic content verified against the material.')
        rejected=review_candidate(candidate_id=candidate.pk,actor=reviewer,action='reject',note='Mock answer is not real academic content.')
        assert rejected.state==GeneratedQuestionCandidate.State.REJECTED
        from apps.questions.models import Question
        assert not Question.objects.filter(topic=topic).exists()


@pytest.mark.django_db
def test_remote_provider_requires_explicit_independent_document_authorization(verified,monkeypatch):
    owner,outsider,rights,academic,requester,reviewer,doc,topic,root=verified
    cfg=dict(NICAT_QUESTION_GENERATION_ENABLED=True,NICAT_QUESTION_AI_PROVIDER='openai',
             NICAT_QUESTION_AI_REMOTE_ENABLED=True,NICAT_AI_MODEL='test-only',
             NICAT_DOCUMENT_PRIVATE_ROOT=root)
    with override_settings(**cfg):
        forbidden=client_for(requester).post(BASE+'jobs/',{'document_id':str(doc.pk),'topic_id':str(topic.pk),
             'count':1,'kind':'mcq','difficulty':'medium'},format='json')
        assert forbidden.status_code==409
        authorize_external(document_id=doc.pk,actor=rights,
            rationale='Verified documented rights, vendor-processing scope, privacy terms and data minimization.')
        response=client_for(requester).post(BASE+'jobs/',{'document_id':str(doc.pk),'topic_id':str(topic.pk),
             'count':1,'kind':'mcq','difficulty':'medium'},format='json')
        assert response.status_code==201,response.data
        jobid=response.data['id']
        quote=doc.extracted_text[:115]
        def fake_provider(**kwargs):
            return [dict(kind='mcq',prompt='After translating point (2,3) by vector (4,1), what point results?',
                         options=['(6,4)','(6,3)','(2,4)','(4,1)'],correct_index=0,
                         explanation='The translated coordinates are the original coordinates plus their offsets.',
                         evidence_quote=quote,rubric=[])]
        monkeypatch.setattr('apps.question_generation.services.generate_questions',fake_provider)
        assert process_job(jobid)=='complete'
        c=QuestionGenerationJob.objects.get(pk=jobid).candidates.first()
        assert c.validation_errors==[]
        approved=review_candidate(candidate_id=c.pk,actor=reviewer,action='approve',
            note='Translation computation, answers, and evidence checked manually.')
        assert approved.state==GeneratedQuestionCandidate.State.APPROVED
        assert approved.bank_revision is None


@pytest.mark.django_db
def test_withdrawal_blocks_queued_generation(verified):
    owner,outsider,rights,academic,requester,reviewer,doc,topic,root=verified
    with override_settings(NICAT_QUESTION_GENERATION_ENABLED=True,NICAT_QUESTION_AI_PROVIDER='mock',NICAT_DOCUMENT_PRIVATE_ROOT=root):
        job=queue_job(document_id=doc.pk,topic_id=topic.pk,actor=requester,count=1,kind='mcq',difficulty='easy')
        doc.state=DocumentSubmission.State.WITHDRAWN
        doc.save(update_fields=['state'])
        assert process_job(job.pk)=='blocked'
        assert GeneratedQuestionCandidate.objects.filter(job=job).count()==0

@pytest.mark.django_db
def test_repeated_active_generation_request_does_not_create_duplicate_job(verified):
    owner, outsider, rights, academic, requester, reviewer, doc, topic, root = verified
    payload = {
        'document_id': str(doc.pk),
        'topic_id': str(topic.pk),
        'count': 2,
        'kind': 'mcq',
        'difficulty': 'medium',
    }
    with override_settings(
        NICAT_QUESTION_GENERATION_ENABLED=True,
        NICAT_QUESTION_AI_PROVIDER='mock',
        NICAT_DOCUMENT_PRIVATE_ROOT=root,
    ):
        first = client_for(requester).post(BASE+'jobs/', payload, format='json')
        assert first.status_code == 201, first.data

        duplicate = client_for(requester).post(BASE+'jobs/', payload, format='json')
        assert duplicate.status_code == 409, duplicate.data
        assert 'already queued or running' in duplicate.data['message']
        assert QuestionGenerationJob.objects.filter(
            document=doc,
            topic=topic,
            state__in=(QuestionGenerationJob.State.QUEUED, QuestionGenerationJob.State.RUNNING),
        ).count() == 1

        # A different topic is a separate, intentional generation request.
        other_topic = Topic.objects.create(unit=doc.unit, title='Colour Theory')
        separate = client_for(requester).post(
            BASE+'jobs/',
            {**payload, 'topic_id': str(other_topic.pk)},
            format='json',
        )
        assert separate.status_code == 201, separate.data
        assert QuestionGenerationJob.objects.filter(
            document=doc,
            state__in=(QuestionGenerationJob.State.QUEUED, QuestionGenerationJob.State.RUNNING),
        ).count() == 2


@pytest.mark.django_db
def test_external_authorization_only_reviewer_gets_minimal_eligible_document_list(verified):
    owner, outsider, rights, academic, requester, reviewer, doc, topic, root = verified
    cfg = dict(
        NICAT_QUESTION_GENERATION_ENABLED=True,
        NICAT_QUESTION_AI_PROVIDER='openai',
        NICAT_QUESTION_AI_REMOTE_ENABLED=True,
        NICAT_DOCUMENT_PRIVATE_ROOT=root,
    )
    with override_settings(**cfg):
        response = client_for(rights).get(BASE+'external-authorizations/')
        assert response.status_code == 200, response.data
        assert response.data['provider'] == 'openai'
        assert len(response.data['items']) == 1
        item = response.data['items'][0]
        assert set(item) == {
            'id', 'title', 'programme', 'unit',
            'external_authorized', 'can_authorize', 'can_revoke',
        }
        assert item['id'] == str(doc.pk)
        assert item['can_authorize'] is True
        assert item['can_revoke'] is False
        assert 'extracted_text' not in item
        assert 'extracted_preview' not in item

        # Rights-only access must not grant generation source/job or candidate access.
        assert client_for(rights).get(BASE+'sources/').status_code == 403
        assert client_for(rights).get(BASE+'jobs/').status_code == 403
        assert client_for(rights).post(BASE+'jobs/', {
            'document_id': str(doc.pk), 'topic_id': str(topic.pk),
            'count': 1, 'kind': 'mcq', 'difficulty': 'medium',
        }, format='json').status_code == 403

        authorized = client_for(rights).post(BASE+'external-authorizations/', {
            'document_id': str(doc.pk),
            'rationale': 'Reviewed ownership permission, vendor processing terms and data minimization.',
            'revoke': False,
        }, format='json')
        assert authorized.status_code == 200, authorized.data
        assert authorized.data['authorized'] is True

        active = client_for(rights).get(BASE+'external-authorizations/')
        active_item = active.data['items'][0]
        assert active_item['external_authorized'] is True
        assert active_item['can_authorize'] is False
        assert active_item['can_revoke'] is True

        revoked = client_for(rights).post(BASE+'external-authorizations/', {
            'document_id': str(doc.pk),
            'rationale': 'Revoke the prior approval after reviewing the changed vendor processing scope.',
            'revoke': True,
        }, format='json')
        assert revoked.status_code == 200, revoked.data
        assert revoked.data['authorized'] is False

        after_revoke = client_for(rights).get(BASE+'external-authorizations/')
        after_item = after_revoke.data['items'][0]
        assert after_item['external_authorized'] is False
        assert after_item['can_authorize'] is True
        assert after_item['can_revoke'] is False

@pytest.mark.django_db
def test_unlisted_upload_progress_review_import_and_student_practice(intake, monkeypatch):
    owner, outsider, rights, academic, programme, unit, data, root = intake
    User = get_user_model()

    # The upload is intentionally not mapped yet and carries no external-AI consent.
    unlisted = {key: value for key, value in data.items() if key != "unit_id"}
    unlisted.update({
        "suggested_unit_title": "Computer Graphics",
        "suggested_unit_code": "CG-301",
        "year_number": 3,
        "semester_number": 1,
    })
    with override_settings(
        NICAT_DOCUMENT_INTAKE_ENABLED=True,
        NICAT_QUESTION_GENERATION_ENABLED=True,
        NICAT_QUESTION_AI_PROVIDER="openai",
        NICAT_QUESTION_AI_REMOTE_ENABLED=True,
        NICAT_AI_MODEL="test-only",
        NICAT_DOCUMENT_PRIVATE_ROOT=root,
        NICAT_STAFF_WORKSPACE_ENABLED=True,
    ):
        uploaded = client_for(owner).post(
            "/api/v1/document-intake/",
            {
                **unlisted,
                "file": SimpleUploadedFile(
                    "graphics.txt",
                    ("Computer graphics studies coordinate geometry and transformations. " * 12).encode(),
                    content_type="text/plain",
                ),
            },
            format="multipart",
        )
        assert uploaded.status_code == 201, uploaded.data
        document_id = uploaded.data["id"]
        assert uploaded.data["state"] == DocumentSubmission.State.PENDING_SCAN
        assert not uploaded.data.get("ai_consent_provider")

        monkeypatch.setattr(
            "apps.document_intake.services.scan_with_clamav",
            lambda path: "clean",
        )
        assert process_one(document_id) == "ready"
        document = DocumentSubmission.objects.get(pk=document_id)
        assert document.state == DocumentSubmission.State.NEEDS_MAPPING
        assert document.ai_consent_provider == ""

        # The verified unit is linked by an authorized mapper before rights review.
        rights.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="document_intake",
                codename="map_document_units",
            )
        )
        map_response = client_for(rights).post(
            f"/api/v1/document-intake/staff/{document_id}/review/",
            {
                "action": "map_unit",
                "unit_id": str(unit.pk),
                "rationale": "Verified this course against the programme curriculum and its unit listing.",
            },
            format="json",
        )
        assert map_response.status_code == 200, map_response.data
        assert map_response.data["state"] == DocumentSubmission.State.PENDING_REVIEW

        rationale = "Verified authorship, permitted question drafting and alignment with the course syllabus."
        rights_response = client_for(rights).post(
            f"/api/v1/document-intake/staff/{document_id}/review/",
            {"action": "rights_clear", "rationale": rationale},
            format="json",
        )
        assert rights_response.status_code == 200, rights_response.data
        academic_response = client_for(academic).post(
            f"/api/v1/document-intake/staff/{document_id}/review/",
            {"action": "academic_approve", "rationale": rationale},
            format="json",
        )
        assert academic_response.status_code == 200, academic_response.data
        document.refresh_from_db()
        assert document.state == DocumentSubmission.State.APPROVED

        # A rights reviewer authorizes the configured vendor; the uploader does not.
        grant(rights, "approve_external_question_ai")
        rights = User.objects.get(pk=rights.pk)
        authorization = client_for(rights).post(
            BASE + "external-authorizations/",
            {
                "document_id": str(document.pk),
                "rationale": "Reviewed the ownership evidence, vendor terms, processing scope and data minimization.",
                "revoke": False,
            },
            format="json",
        )
        assert authorization.status_code == 200, authorization.data
        assert authorization.data["authorized"] is True

        requester = User.objects.create_user(
            email="unlisted-generation-requester@example.test",
            password="GoodPass123!",
            is_staff=True,
        )
        reviewer = User.objects.create_user(
            email="unlisted-question-reviewer@example.test",
            password="GoodPass123!",
            is_staff=True,
        )
        publisher = User.objects.create_user(
            email="unlisted-question-publisher@example.test",
            password="GoodPass123!",
            is_staff=True,
        )
        grant(requester, "request_question_generation")
        grant(reviewer, "review_question_candidate")
        grant(publisher, "import_question_candidate")
        for codename in (
            "add_question",
            "add_questionrevision",
            "change_questionrevision",
        ):
            publisher.user_permissions.add(
                Permission.objects.get(
                    content_type__app_label="questions",
                    codename=codename,
                )
            )
        assert not publisher.has_perm("question_generation.request_question_generation")
        assert not publisher.has_perm("question_generation.review_question_candidate")

        topic = Topic.objects.create(unit=unit, title="Computer Graphics Transformations")
        queued = client_for(requester).post(
            BASE + "jobs/",
            {
                "document_id": str(document.pk),
                "topic_id": str(topic.pk),
                "count": 1,
                "kind": "mcq",
                "difficulty": "medium",
            },
            format="json",
        )
        assert queued.status_code == 201, queued.data
        job = QuestionGenerationJob.objects.get(pk=queued.data["id"])

        def student_document():
            history = client_for(owner).get("/api/v1/document-intake/")
            assert history.status_code == 200, history.data
            return next(item for item in history.data["items"] if item["id"] == str(document.pk))

        # The upload remains approved for question drafting while a manual job is queued.
        assert student_document()["question_status"] == "queued"

        quote = document.extracted_text[:115]

        def fake_provider(**kwargs):
            return [
                dict(
                    kind="mcq",
                    prompt="After translating point (2,3) by vector (4,1), what point results?",
                    options=["(6,4)", "(6,3)", "(2,4)", "(4,1)"],
                    correct_index=0,
                    explanation="The translated coordinates are the original coordinates plus their offsets.",
                    evidence_quote=quote,
                    rubric=[],
                )
            ]

        monkeypatch.setattr("apps.question_generation.services.generate_questions", fake_provider)
        assert process_job(job.pk) == "complete"
        student_progress = student_document()
        assert student_progress["question_status"] == "review"
        assert student_progress["question_counts"] == {
            "total": 1,
            "pending": 1,
            "approved": 0,
            "published": 0,
            "declined": 0,
        }

        reviewer_inbox = client_for(reviewer).get(BASE + "inbox/")
        assert reviewer_inbox.status_code == 200, reviewer_inbox.data
        candidate_row = next(
            item for item in reviewer_inbox.data["items"]
            if item["document"] == document.title
        )
        assert candidate_row["state"] == GeneratedQuestionCandidate.State.DRAFT
        assert candidate_row["requires_import"] is True

        # A publisher without review permission cannot inspect unreviewed drafts
        # or access the generation-job detail API.
        publisher_inbox_before = client_for(publisher).get(BASE + "inbox/")
        assert publisher_inbox_before.status_code == 200, publisher_inbox_before.data
        assert publisher_inbox_before.data["items"] == []
        assert publisher_inbox_before.data["total"] == 0
        assert client_for(publisher).get(BASE + "jobs/").status_code == 403

        candidate_id = candidate_row["id"]
        approved = client_for(reviewer).post(
            BASE + f"candidates/{candidate_id}/action/",
            {
                "action": "approve",
                "note": "Checked the answer, explanation, evidence and publication permissions carefully.",
                "topic_id": str(topic.pk),
                "review_confirmed": True,
                "review_version": candidate_row["review_version"],
            },
            format="json",
        )
        assert approved.status_code == 200, approved.data
        assert approved.data["state"] == GeneratedQuestionCandidate.State.APPROVED
        assert approved.data.get("bank_revision_id") is None
        assert student_document()["question_status"] == "ready_to_import"

        # An import-only staff member can open the queue and overview without
        # being granted review or question-generation request permission.
        overview = client_for(publisher).get("/api/v1/staff/overview/")
        assert overview.status_code == 200, overview.data
        assert overview.data["permissions"]["review_questions"] is True
        assert overview.data["permissions"]["generate"] is False
        assert overview.data["tools"]["question_generation_review"] is False
        assert overview.data["tools"]["question_generation_import"] is True
        assert overview.data["counts"]["questions_pending"] == 1

        publisher_inbox = client_for(publisher).get(BASE + "inbox/")
        assert publisher_inbox.status_code == 200, publisher_inbox.data
        approved_row = next(
            item for item in publisher_inbox.data["items"]
            if item["id"] == candidate_id
        )
        assert approved_row["state"] == GeneratedQuestionCandidate.State.APPROVED
        assert approved_row["requires_import"] is True

        imported = client_for(publisher).post(
            BASE + f"candidates/{candidate_id}/action/",
            {"action": "import"},
            format="json",
        )
        assert imported.status_code == 200, imported.data
        assert imported.data["status"] == "published"
        assert student_document()["question_status"] == "published"
        assert student_document()["question_counts"]["published"] == 1

        # The published question can now be selected by the student's practice flow.
        catalogue = client_for(owner).get("/api/v1/practice/catalogue/")
        assert catalogue.status_code == 200, catalogue.data
        available_unit = next(
            item for item in catalogue.data["units"] if item["id"] == str(unit.pk)
        )
        assert available_unit["count"] >= 1
        practice = client_for(owner).post(
            "/api/v1/practice/sessions/",
            {
                "unit_id": str(unit.pk),
                "topic_id": str(topic.pk),
                "count": 1,
            },
            format="json",
        )
        assert practice.status_code == 201, practice.data
        assert practice.data["mode"] == "practice"
        assert len(practice.data["questions"]) == 1
