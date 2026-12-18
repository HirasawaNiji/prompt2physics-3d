from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from backend.inquiry.service import router as inquiry_router
from backend.inquiry.tutor import router as tutor_router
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

app = FastAPI(title="Prompt2Physics 3D", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def protect_local_model(request: Request, call_next):
    # Do not let unrelated browser origins spend the local lab's model quota.
    if request.method == "POST" and request.url.hostname in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
            return Response(status_code=403)
    return await call_next(request)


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


app.include_router(inquiry_router)
app.include_router(tutor_router)
three_dir = Path(__file__).resolve().parent.parent / "node_modules" / "three"
if (three_dir / "build" / "three.module.min.js").is_file():
    app.mount("/three", StaticFiles(directory=str(three_dir)), name="three")
else:
    # Preserve the original CDN option for checkouts without the local npm package.
    @app.get("/three/{resource:path}", include_in_schema=False)
    def three_cdn(resource: str):
        return RedirectResponse(f"https://unpkg.com/three@0.169.0/{resource}")


web_dir = Path(__file__).resolve().parent.parent / "web_demo"
if web_dir.exists():
    app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web_demo")
