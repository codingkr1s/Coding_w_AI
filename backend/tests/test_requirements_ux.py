"""P1 experience: context-aware assistance, proposals that never apply silently, the explicit AI review."""

import httpx
import pytest

from wingman.api import create_app
from wingman.llm.base import LLMRequest
from wingman.models.requirements import RequirementsDoc
from wingman.models.requirements_ai import AiReview, Suggestions


@pytest.fixture
async def client(settings, router):
    app = create_app(settings, router)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        client.app = app
        client.calls = []
        original = router.complete

        async def spy(**kwargs):
            client.calls.append(kwargs["task"])
            client.last = kwargs
            return await original(**kwargs)

        router.complete = spy  # type: ignore[method-assign]
        yield client


async def wait(client, pid):
    await client.app.state.orchestrator.join(pid)


async def make_project(client, approve=False):
    pid = (await client.post("/api/projects", json={"name": "Todo", "description": "A simple to-do app for myself."})).json()["id"]
    await wait(client, pid)
    await client.post(f"/api/projects/{pid}/answers", json={"answers": []})
    await wait(client, pid)
    if approve:
        await client.post(f"/api/projects/{pid}/approve", json={"phase": "requirements"})
        await wait(client, pid)
    return pid


def project_of(client, pid):
    return client.app.state.orchestrator.store.get(pid)


async def test_reading_requirements_never_calls_the_llm(client):
    pid = await make_project(client)
    before = len(client.calls)
    for _ in range(3):
        data = (await client.get(f"/api/projects/{pid}/requirements")).json()
    assert len(client.calls) == before
    assert data["suggestions"] == [] and data["ai_review"] is None  # "not reviewed" is the absence of a result


async def test_assist_explain_answers_without_changing_anything(client):
    pid = await make_project(client)
    version = (await client.get(f"/api/projects/{pid}/requirements")).json()["version"]
    r = await client.post(f"/api/projects/{pid}/requirements/assist", json={"action": "explain", "requirement_id": "REQ-1"})
    assert r.status_code == 202
    await wait(client, pid)
    chat = project_of(client, pid).chat()
    assert chat[-2]["role"] == "developer" and chat[-2]["payload"]["context"]["requirement_id"] == "REQ-1"
    assert chat[-1]["agent"] == "analyst" and chat[-1]["payload"]["context"]["action"] == "explain"
    assert (await client.get(f"/api/projects/{pid}/requirements")).json()["version"] == version


async def test_assist_gives_the_model_the_real_requirement(client):
    pid = await make_project(client)
    await client.post(f"/api/projects/{pid}/requirements/assist", json={"action": "check", "requirement_id": "REQ-2"})
    await wait(client, pid)
    sent = client.last["messages"][0]["content"]
    doc = (await client.get(f"/api/projects/{pid}/requirements")).json()["document"]
    req2 = next(r for r in doc["requirements"] if r["id"] == "REQ-2")
    assert "### Requirement in focus" in sent and req2["statement"] in sent
    assert client.last["task"] == "analyst.assist.check"


async def test_assist_rejects_unknown_requirement_and_action(client):
    pid = await make_project(client)
    assert (await client.post(f"/api/projects/{pid}/requirements/assist", json={"action": "explain", "requirement_id": "REQ-999"})).status_code == 409
    assert (await client.post(f"/api/projects/{pid}/requirements/assist", json={"action": "delete", "requirement_id": "REQ-1"})).status_code == 422


async def test_suggestion_is_pending_until_accepted_and_then_versioned(client):
    pid = await make_project(client, approve=True)
    meta = project_of(client, pid).meta()
    v0 = meta.versions["requirements"]
    assert meta.phases["requirements"].status == "approved" and meta.phases["design"].status in ("review", "approved")

    await client.post(f"/api/projects/{pid}/requirements/assist", json={"action": "suggest", "requirement_id": "REQ-1"})
    await wait(client, pid)
    data = (await client.get(f"/api/projects/{pid}/requirements")).json()
    # Nothing changed: the approved base is untouched, the design is not stale, and the proposal waits.
    assert data["version"] == v0
    assert project_of(client, pid).meta().phases["requirements"].status == "approved"
    assert project_of(client, pid).meta().phases["design"].status != "stale"
    [item] = data["suggestions"]
    assert item["status"] == "pending" and item["diff"]["changed"] == ["REQ-1"] and item["requirement_id"] == "REQ-1"

    r = await client.post(f"/api/projects/{pid}/requirements/suggestions/{item['id']}/accept")
    assert r.status_code == 200 and r.json()["version"] == v0 + 1
    meta = project_of(client, pid).meta()
    assert meta.phases["requirements"].status == "review"  # reopened after approval
    assert meta.phases["design"].status == "stale"          # downstream is marked out of date
    new = (await client.get(f"/api/projects/{pid}/requirements")).json()
    assert new["suggestions"][0]["status"] == "accepted"
    assert "AI suggestion" in next(r for r in new["document"]["requirements"] if r["id"] == "REQ-1")["source"]
    assert any("Accepted AI suggestion" in h["summary"] for h in project_of(client, pid).history())
    # resolved once: a second accept is refused
    assert (await client.post(f"/api/projects/{pid}/requirements/suggestions/{item['id']}/accept")).status_code == 409


async def test_rejected_suggestion_changes_nothing(client):
    pid = await make_project(client)
    v0 = project_of(client, pid).meta().versions["requirements"]
    await client.post(f"/api/projects/{pid}/requirements/assist", json={"action": "suggest", "requirement_id": "REQ-1"})
    await wait(client, pid)
    sid = project_of(client, pid).read("suggestions", Suggestions).items[0].id
    assert (await client.post(f"/api/projects/{pid}/requirements/suggestions/{sid}/reject")).status_code == 200
    data = (await client.get(f"/api/projects/{pid}/requirements")).json()
    assert data["version"] == v0 and data["suggestions"][0]["status"] == "rejected"


async def test_suggestion_becomes_outdated_after_another_edit(client):
    pid = await make_project(client)
    await client.post(f"/api/projects/{pid}/requirements/assist", json={"action": "suggest", "requirement_id": "REQ-1"})
    await wait(client, pid)
    doc = (await client.get(f"/api/projects/{pid}/requirements")).json()["document"]
    doc["requirements"][2]["title"] = "Edited by hand"
    assert (await client.put(f"/api/projects/{pid}/requirements", json=doc)).status_code == 200
    data = (await client.get(f"/api/projects/{pid}/requirements")).json()
    assert data["suggestions"][0]["status"] == "outdated"
    r = await client.post(f"/api/projects/{pid}/requirements/suggestions/{data['suggestions'][0]['id']}/accept")
    assert r.status_code == 409 and "changed" in r.json()["detail"]


async def test_chat_change_request_is_a_proposal_not_a_silent_edit(client):
    pid = await make_project(client)
    v0 = project_of(client, pid).meta().versions["requirements"]
    await client.post(f"/api/projects/{pid}/chat", json={"text": "Make the first requirement stricter"})
    await wait(client, pid)
    assert project_of(client, pid).meta().versions["requirements"] == v0
    assert project_of(client, pid).chat()[-1]["kind"] in ("suggestion", "text")


async def test_chat_with_requirement_context_reaches_the_analyst_with_that_requirement(client):
    pid = await make_project(client)
    await client.post(f"/api/projects/{pid}/chat", json={"text": "Why does this exist?", "context": {"requirement_id": "REQ-3"}})
    await wait(client, pid)
    sent = client.last["messages"][0]["content"]
    assert client.last["agent"] == "analyst" and "Evidence: Requirement in focus" in sent and '"REQ-3"' in sent
    developer = [m for m in project_of(client, pid).chat() if m["role"] == "developer"][-1]
    assert developer["payload"]["context"]["requirement_id"] == "REQ-3"


async def test_chat_context_must_look_like_a_requirement_id(client):
    pid = await make_project(client)
    r = await client.post(f"/api/projects/{pid}/chat", json={"text": "hi", "context": {"requirement_id": "../etc"}})
    assert r.status_code == 422


async def test_ai_review_runs_only_on_request_and_issues_are_resolved_explicitly(client):
    pid = await make_project(client)
    assert project_of(client, pid).read("airreview", AiReview) is None
    assert (await client.post(f"/api/projects/{pid}/requirements/review")).status_code == 202
    await wait(client, pid)
    review = (await client.get(f"/api/projects/{pid}/requirements")).json()["ai_review"]
    assert review["status"] == "issues" and review["requirements_version"] == 1 and len(review["issues"]) == 1
    issue = review["issues"][0]
    assert issue["status"] == "open" and issue["requirement_ids"] and issue["fix"]
    v0 = project_of(client, pid).meta().versions["requirements"]
    assert v0 == 1  # the review itself changed nothing

    r = await client.post(f"/api/projects/{pid}/requirements/review/issues/{issue['id']}/accept")
    assert r.status_code == 200
    assert project_of(client, pid).meta().versions["requirements"] == v0 + 1
    after = (await client.get(f"/api/projects/{pid}/requirements")).json()["ai_review"]
    assert after["issues"][0]["status"] == "accepted"
    assert after["requirements_version"] == 1  # so the UI can say the review is older than the document
    assert (await client.post(f"/api/projects/{pid}/requirements/review/issues/{issue['id']}/dismiss")).status_code == 409


async def test_ai_review_dismiss_changes_nothing(client):
    pid = await make_project(client)
    await client.post(f"/api/projects/{pid}/requirements/review")
    await wait(client, pid)
    v0 = project_of(client, pid).meta().versions["requirements"]
    r = await client.post(f"/api/projects/{pid}/requirements/review/issues/I1/dismiss")
    assert r.status_code == 200 and project_of(client, pid).meta().versions["requirements"] == v0


async def test_ai_review_with_no_findings_is_reported_as_such(client, monkeypatch):
    from wingman.agents.analyst import RequirementsAnalyst
    from wingman.models.requirements_ai import RequirementsReviewOut

    async def clean(self, doc, clar):
        return RequirementsReviewOut(summary="Sound.", issues=[])

    monkeypatch.setattr(RequirementsAnalyst, "review_document", clean)
    pid = await make_project(client)
    await client.post(f"/api/projects/{pid}/requirements/review")
    await wait(client, pid)
    review = (await client.get(f"/api/projects/{pid}/requirements")).json()["ai_review"]
    assert review["status"] == "no_issues" and review["issues"] == []


async def test_failed_review_is_never_reported_as_clean(client, monkeypatch):
    from wingman.agents.analyst import RequirementsAnalyst

    async def boom(self, doc, clar):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(RequirementsAnalyst, "review_document", boom)
    pid = await make_project(client)
    await client.post(f"/api/projects/{pid}/requirements/review")
    await wait(client, pid)
    review = (await client.get(f"/api/projects/{pid}/requirements")).json()["ai_review"]
    assert review["status"] == "failed" and "model unavailable" in review["error"]
    assert project_of(client, pid).meta().phases["requirements"].status == "review"  # the phase is not failed by it


async def test_review_drops_references_to_unknown_requirements(client, monkeypatch):
    from wingman.agents.analyst import RequirementsAnalyst
    from wingman.models.requirements_ai import RequirementsReviewOut, ReviewIssueOut

    async def odd(self, doc, clar):
        bad = doc.requirements[0].model_copy(update={"id": "REQ-777"})
        return RequirementsReviewOut(summary="x", issues=[ReviewIssueOut(
            kind="gap", severity="low", title="t", explanation="e", requirement_ids=["REQ-1", "REQ-404"], fix=[bad])])

    monkeypatch.setattr(RequirementsAnalyst, "review_document", odd)
    pid = await make_project(client)
    await client.post(f"/api/projects/{pid}/requirements/review")
    await wait(client, pid)
    [issue] = (await client.get(f"/api/projects/{pid}/requirements")).json()["ai_review"]["issues"]
    assert issue["requirement_ids"] == ["REQ-1"] and issue["fix"] == []
    assert (await client.post(f"/api/projects/{pid}/requirements/review/issues/I1/accept")).status_code == 409


async def test_new_requirement_from_review_gets_a_fresh_id(client, monkeypatch):
    from wingman.agents.analyst import RequirementsAnalyst
    from wingman.models.requirements_ai import RequirementsReviewOut, ReviewIssueOut

    async def gap(self, doc, clar):
        new = doc.requirements[0].model_copy(update={"id": "REQ-NEW", "title": "Export data"})
        return RequirementsReviewOut(summary="x", issues=[ReviewIssueOut(
            kind="gap", severity="low", title="No export", explanation="e", requirement_ids=[], fix=[new])])

    monkeypatch.setattr(RequirementsAnalyst, "review_document", gap)
    pid = await make_project(client)
    before = len(project_of(client, pid).read("requirements", RequirementsDoc).requirements)
    await client.post(f"/api/projects/{pid}/requirements/review")
    await wait(client, pid)
    assert (await client.post(f"/api/projects/{pid}/requirements/review/issues/I1/accept")).status_code == 200
    doc = project_of(client, pid).read("requirements", RequirementsDoc)
    ids = [r.id for r in doc.requirements]
    assert len(ids) == before + 1 and len(set(ids)) == len(ids) and "REQ-NEW" not in ids
