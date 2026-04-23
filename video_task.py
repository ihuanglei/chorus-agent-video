import logging
import os

from pydantic import BaseModel
from pathlib import Path

from langchain.messages import SystemMessage, HumanMessage

from core import Task, Agent, AgentException
from libs.llm import LLM
from libs.utils import now
from libs.trace import trace

from .util import get_douyin_video_url

from worker.loader import PromptLoader

logger = logging.getLogger("Video")

ROOT = Path(__file__).parent.parent.parent.parent.parent

VIDEO_DIR = ROOT / "tmp" / "video"

parent = Path(__file__).parent

Path(VIDEO_DIR).mkdir(parents=True, exist_ok=True)

URL_PROMPT = PromptLoader(Path(parent / "url.md")).load()

VIDEO_PLATFROM: dict[str, callable] = {
    "douyin": get_douyin_video_url,
    "bilibili": ...,
}


class VideoURL(BaseModel):
    url: str
    platform: str


class VideoURLExtract(BaseModel):
    status: str  # "success" | "error"
    urls: list[VideoURL] | None = None
    error: str | None = None


class VideoUrlParseAgent(Agent):

    def __init__(self):
        super().__init__("custom.agent.video.url_parse")
        self.model = LLM.create_with_structured_output(
            VideoURLExtract,
            model=os.getenv("VIDEO_API_MODEL_NAME") or os.getenv("API_MODEL_NAME"),
            model_provider=os.getenv("VIDEO_API_PROVIDER") or os.getenv("API_PROVIDER"),
            base_url=os.getenv("VIDEO_API_URL") or os.getenv("API_URL"),
            temperature=0,
        )

    async def run(self, state: dict[str, any]) -> dict[str, any]:
        content = state.get("content")
        if not content:
            raise AgentException("content empty")

        messages = [SystemMessage(content=URL_PROMPT), HumanMessage(content=content)]

        video_url_extract: VideoURLExtract = await self.model.ainvoke(messages)

        if video_url_extract.status == "error":
            raise AgentException(f"Invalid content {video_url_extract.error}")

        video_url = video_url_extract.urls[0] if len(video_url_extract.urls) > 0 else None

        if not video_url:
            raise AgentException(f"Link does not exist {content}.")

        platfrom = video_url.platform
        if not platfrom in VIDEO_PLATFROM:
            raise AgentException(f"Unsupported video platforms {platfrom}.")

        state["video_url"] = video_url.url
        state["platfrom"] = platfrom
        return state


class VideoAgent(Agent):
    def __init__(self):
        super().__init__("custom.agent.video")

    async def run(self, state: dict[str, any]) -> dict[str, any]:
        video_url = state.get("video_url")
        platfrom = state.get("platfrom")

        ret = await VIDEO_PLATFROM[platfrom](video_url)
        if not ret:
            raise AgentException(f"error: {ret}")

        print("=" * 10)
        print(video_url, platfrom, ret)
        print("=" * 10)


class VideoTask(Task):

    def __init__(self, task_id: str):
        self.task_id = task_id
        super().__init__("custom.task.video")

    def build(self) -> None:

        video_parse_agent = VideoUrlParseAgent()
        video_parse_agent.task_id = self.task_id

        video_agent = VideoAgent()
        video_agent.task_id = self.task_id

        self.add_agent("video_parse_agent", video_parse_agent)
        self.add_agent("video_agent", video_agent)

        self.add_flow("video_parse_agent", "video_agent")

        report_lines = [
            "---",
            f"id: {self.task_id}",
            f"name: {self.name}",
            f"input: 抖音视频分析",
            f"type: video",
            f"created: `{now()}`",
            "---\n",
        ]

        trace(self.task_id, "build_task", report_lines, input="抖音视频分析")
