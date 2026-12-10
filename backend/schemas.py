from typing import Literal, Optional
from pydantic import BaseModel, Field

EnvironmentName = Literal["earth", "moon", "mars"]
NLStrategy = Literal["grounded", "prompt_only", "goal_seeking", "socratic"]

GRAVITY_MAP: dict[str, float] = {
    "earth": 9.81,
    "moon": 1.62,
    "mars": 3.71,
}


class ExperimentState(BaseModel):
    """Current controlled parameters of the 3D projectile experiment."""

    speed_mps: float = Field(20.0, gt=0.0, le=200.0)
    angle_deg: float = Field(45.0, ge=0.0, le=90.0)
    environment: EnvironmentName = "earth"


class PhysicsCommand(BaseModel):
    """Strictly typed command parsed from natural language."""

    action: Literal["run_experiment", "reset", "invalid_request"]
    speed_mps: Optional[float] = None
    angle_deg: Optional[float] = None
    delta_speed_mps: Optional[float] = None
    delta_angle_deg: Optional[float] = None
    environment: Optional[EnvironmentName] = None
    changed_fields: list[str] = Field(default_factory=list)
    reason_if_invalid: Optional[str] = None


class SocraticOutput(BaseModel):
    """Structured output for Socratic tutor mode."""

    explanation: str
    suggested_followup: str


class TrajectoryPoint(BaseModel):
    t: float
    x: float
    y: float
    vx: float
    vy: float


class TrajectorySummary(BaseModel):
    range_m: float
    max_height_m: float
    flight_time_s: float
    impact_speed_mps: float
    gravity_mps2: float


class SimulationResult(BaseModel):
    state: ExperimentState
    summary: TrajectorySummary
    points: list[TrajectoryPoint]


class StepRequest(BaseModel):
    user_prompt: str
    prediction: Optional[str] = None
    mode: NLStrategy = "grounded"
    target_distance_m: Optional[float] = None
    current_state: ExperimentState = Field(default_factory=ExperimentState)
    previous_summary: Optional[TrajectorySummary] = None


class StepResponse(BaseModel):
    mode: NLStrategy
    valid_command: bool
    error_message: Optional[str] = None
    parsed_command: Optional[dict] = None
    new_state: ExperimentState
    changed_fields: list[str] = Field(default_factory=list)
    simulation: Optional[SimulationResult] = None
    explanation: str
    hit_target: Optional[bool] = None
    suggested_followup: Optional[str] = None
    raw_model_output: Optional[str] = None


class HistoryEntry(BaseModel):
    turn: int
    mode: str
    user_prompt: str
    prediction: Optional[str] = None
    state: ExperimentState
    changed_fields: list[str]
    summary: TrajectorySummary


class SummaryRequest(BaseModel):
    entries: list[HistoryEntry]


class SummaryResponse(BaseModel):
    summary_markdown: str


class TutorChatRequest(BaseModel):
    user_message: str
    current_state: ExperimentState
    latest_summary: Optional[TrajectorySummary] = None
    latest_prediction: Optional[str] = None
    recent_messages: list[dict] = Field(default_factory=list)


class TutorChatResponse(BaseModel):
    reply: str
    suggested_followup: Optional[str] = None
