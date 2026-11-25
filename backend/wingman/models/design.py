"""P2/P3 artefact: one structured design model, the single source of truth.

All UML diagrams are generated views of this model, so a change to a class
shows up in the class, sequence and component diagrams at once.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TechStack(BaseModel):
    language: str = Field(description='Implementation language, e.g. "Python 3.12".')
    interface: Literal["cli", "web", "api"] = Field(description="How users interact with the system.")
    frameworks: list[str]
    persistence: str = Field(description='e.g. "SQLite via sqlite3", "none (in-memory)".')


class Actor(BaseModel):
    name: str = Field(description="A role outside the system, e.g. 'Customer' or 'Payment Provider'.")
    kind: Literal["human", "system"]
    description: str


class UseCase(BaseModel):
    id: str = Field(description='"UC-<n>".')
    name: str = Field(description="Verb + object, a user goal, e.g. 'Report damage'.")
    description: str
    actors: list[str] = Field(description="Names of participating actors.")
    requirement_ids: list[str] = Field(description="REQ ids this use case realizes.")
    includes: list[str] = Field(description="UC ids this use case always includes.")
    extends: list[str] = Field(description="UC ids this use case optionally extends.")


class Attribute(BaseModel):
    name: str
    type: str
    visibility: Literal["public", "private", "protected"]


class Parameter(BaseModel):
    name: str
    type: str


class Method(BaseModel):
    name: str = Field(description="snake_case method name, exactly as it will appear in code.")
    parameters: list[Parameter]
    returns: str
    description: str
    requirement_ids: list[str]


class DomainClass(BaseModel):
    name: str = Field(description="Singular PascalCase noun, exactly as it will appear in code.")
    kind: Literal["entity", "value", "service", "repository", "controller", "enum", "interface", "external"]
    description: str
    attributes: list[Attribute]
    methods: list[Method]
    enum_values: list[str] = Field(description="Only for kind 'enum'; otherwise empty.")
    requirement_ids: list[str]


class Relationship(BaseModel):
    source: str = Field(description="Class name.")
    target: str = Field(description="Class name.")
    kind: Literal["association", "aggregation", "composition", "inheritance", "realization", "dependency"]
    label: str = Field(description="Verb phrase read from source to target, e.g. 'owns'.")
    source_multiplicity: str = Field(description='e.g. "1", "0..1", "*", "1..*"; empty for inheritance.')
    target_multiplicity: str


class SequenceStep(BaseModel):
    kind: Literal["call", "return", "async", "create", "note", "alt", "else", "opt", "loop", "end"]
    source: str = Field(description="Sending participant; for notes the participant the note is attached to.")
    target: str = Field(description="Receiving participant; empty for notes and fragment markers.")
    text: str = Field(description="Call: method(args) of the target class. Return: value. alt/else/opt/loop: guard.")


class SequenceDiagram(BaseModel):
    id: str = Field(description='"SEQ-<n>".')
    title: str
    use_case_ids: list[str]
    participants: list[str] = Field(description="Actor, class or component names, left to right.")
    steps: list[SequenceStep]


class Component(BaseModel):
    name: str
    kind: Literal["frontend", "backend", "service", "database", "external", "cli", "worker", "library"]
    technology: str
    description: str
    classes: list[str] = Field(description="Names of classes implemented in this component.")
    requirement_ids: list[str]


class Connector(BaseModel):
    source: str = Field(description="Component name.")
    target: str = Field(description="Component name.")
    label: str = Field(description="Protocol or interaction, e.g. 'HTTP/JSON', 'SQL'.")


class DeploymentNode(BaseModel):
    name: str
    kind: Literal["container", "host", "device", "browser", "cloud"]
    technology: str
    components: list[str] = Field(description="Names of components deployed on this node.")


class DesignDecision(BaseModel):
    id: str = Field(description='"DD-<n>".')
    title: str
    decision: str
    rationale: str
    alternatives: list[str] = Field(description="Options considered and why they lost.")
    requirement_ids: list[str]


class DesignModel(BaseModel):
    system_name: str
    architecture_style: str = Field(description="One line, e.g. 'Layered web app: REST API + SQLite'.")
    tech_stack: TechStack
    actors: list[Actor]
    use_cases: list[UseCase]
    classes: list[DomainClass]
    relationships: list[Relationship]
    sequences: list[SequenceDiagram]
    components: list[Component]
    connectors: list[Connector]
    deployment: list[DeploymentNode]
    decisions: list[DesignDecision]


class DesignRevision(BaseModel):
    design: DesignModel
    change_summary: str = Field(description="What changed in the design and why, referencing ids and names.")


class DesignProposal(BaseModel):
    """A design change asked for in the chat before the design is approved. It changes nothing until the developer
    accepts it; accepting writes it through the normal versioned path (diagrams, review)."""

    id: str
    ts: float
    instruction: str
    summary: str
    base_version: int                                  # the design version the proposal was made from
    design: DesignModel
    diff: dict[str, list[str]] = {}
    unrequested: dict[str, list[str]] = {}             # removed/changed elements the request did not name
    findings: list[str] = []                           # rule findings (errors) of the proposed design
    status: Literal["pending", "accepted", "rejected", "outdated"] = "pending"


class DesignProposals(BaseModel):
    items: list[DesignProposal] = []
