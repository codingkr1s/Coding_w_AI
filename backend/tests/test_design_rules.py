from wingman.models.design import SequenceStep
from wingman.tools.design_rules import check_design, looks_plural, method_name


def test_fixture_design_has_no_errors(design, requirements):
    findings, coverage = check_design(design, requirements)
    assert [f for f in findings if f.severity == "error"] == []
    assert coverage["REQ-1"] == ["UC-1"]


def test_uncovered_requirement_is_an_error(design, requirements):
    design.use_cases = [uc for uc in design.use_cases if uc.id != "UC-6"]  # UC-6 realizes REQ-7
    findings, _ = check_design(design, requirements)
    assert any(f.severity == "error" and "REQ-7" in f.message for f in findings)


def test_sequence_call_to_unknown_method_is_an_error(design, requirements):
    design.sequences[0].steps.append(
        SequenceStep(kind="call", source="TaskController", target="TaskService", text="archive_task(task_id)")
    )
    findings, _ = check_design(design, requirements)
    assert any("TaskService.archive_task()" in f.message and f.severity == "error" for f in findings)


def test_dangling_requirement_reference(design, requirements):
    design.classes[0].requirement_ids.append("REQ-99")
    findings, _ = check_design(design, requirements)
    assert any("REQ-99" in f.message for f in findings)


def test_class_outside_components_and_plural_names(design, requirements):
    design.classes[0].name = "Tasks"
    findings, _ = check_design(design, requirements)
    messages = " ".join(f.message for f in findings)
    assert "looks plural" in messages
    assert "unknown class 'Task'" in messages  # components still refer to the old name


def test_helpers():
    assert method_name("create_task(title, due)") == "create_task"
    assert method_name("self.repo.add(task)") == "add"
    assert method_name("POST /tasks") is None
    assert looks_plural("Tasks") and looks_plural("Categories")
    assert not looks_plural("TaskStatus") and not looks_plural("Address") and not looks_plural("Analysis")
