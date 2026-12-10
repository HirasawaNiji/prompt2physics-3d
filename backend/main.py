from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from backend.models.grounded_agent import (
    chat_with_socratic_tutor,
    run_grounded_step,
    summarize_experiment_history,
)
from backend.models.prompt_only import run_prompt_only_step
from backend.physics import simulate_projectile
from backend.schemas import (
    ExperimentState,
    SimulationResult,
    StepRequest,
    StepResponse,
    SummaryRequest,
    SummaryResponse,
    TutorChatRequest,
    TutorChatResponse,
)

app = FastAPI(title="NLP 3D Physics Lab API", version="1.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/simulate", response_model=SimulationResult)
def simulate(state: ExperimentState):
    return simulate_projectile(state)


@app.post("/api/step", response_model=StepResponse)
def step(req: StepRequest):
    if req.mode == "prompt_only":
        return run_prompt_only_step(
            user_prompt=req.user_prompt,
            current_state=req.current_state,
            prediction=req.prediction,
            previous_summary=req.previous_summary,
        )
    return run_grounded_step(
        user_prompt=req.user_prompt,
        current_state=req.current_state,
        prediction=req.prediction,
        previous_summary=req.previous_summary,
        strategy=req.mode,
        target_distance_m=req.target_distance_m,
    )


@app.post("/api/summarize_history", response_model=SummaryResponse)
def summarize_history(req: SummaryRequest):
    return SummaryResponse(summary_markdown=summarize_experiment_history(req.entries))


@app.post("/api/tutor_chat", response_model=TutorChatResponse)
def tutor_chat(req: TutorChatRequest):
    reply, followup = chat_with_socratic_tutor(
        user_message=req.user_message,
        current_state=req.current_state,
        latest_summary=req.latest_summary,
        latest_prediction=req.latest_prediction,
        recent_messages=req.recent_messages,
    )
    return TutorChatResponse(reply=reply, suggested_followup=followup)


web_dir = Path(__file__).resolve().parent.parent / "web_demo"
if web_dir.exists():
    app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web_demo")
