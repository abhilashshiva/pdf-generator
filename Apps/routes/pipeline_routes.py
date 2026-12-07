from Apps.library_import import APIRouter, HTTPException
from Apps.models_journal import PulsusInputStr, LocalPipelineRequest
from Apps.services.pipeline_service import PipelineService

router = APIRouter(prefix="/pipeline", tags=["Pipeline"])


@router.post("/journal-full-process")
async def journal_full_process(journal: PulsusInputStr):
    """
    Route that triggers the full journal -> PDF pipeline.
    """
    return await PipelineService.process_journal(journal)


@router.post("/generate-local")
async def generate_local(payload: LocalPipelineRequest):
    """
    Generate journal HTML and PDF from pre-generated content without any API keys.
    """
    return await PipelineService.process_local_journal(payload)