import logging
import toml
import asyncio
import uuid

from pathlib import Path
from pydantic import BaseModel
from core import Backend
from worker.registry import register_backend
from worker.store import RedisStore, QueueData, pop_from_queue
from worker.engine import Engine

from .video_task import VideoTask

logger = logging.getLogger("Backend")

parent = Path(__file__).parent

config_file = parent / "config.toml"

name = "Video"


class client(BaseModel):
    name: str
    redis_host: str
    redis_port: int
    redis_password: str | None = None
    redis_db: int


class Config(BaseModel):
    clients: list[client]


@register_backend(name)
class VideoBackend(Backend):

    def __init__(self):
        super().__init__()
        data = toml.load(config_file)
        self.config = Config(**data)

    async def startup(self):
        logger.info(f"{name} startup")

        self.engine = Engine()
        self._running = True
        tasks = []

        for client in self.config.clients:
            queue = RedisStore(host=client.redis_host, port=client.redis_port, password=client.redis_password, db=client.redis_db)
            tasks.append(asyncio.create_task(self.loop(queue)))
            logger.info(f"<{name}> monitor[redis]: {client.name}@{client.redis_host}:{client.redis_port}/{client.redis_db}")

        return tasks

    async def loop(self, redis_store: RedisStore):
        while self._running:
            try:
                queue_data: QueueData = await pop_from_queue("ai_video", redis_store)
                logger.info(f"Video Queue pick data: {queue_data}")
                task_id = str(uuid.uuid4())

                task = VideoTask(task_id)
                asyncio.create_task(self.safe_run(task_id, task, queue_data.payload))

            except Exception as e:
                logger.error(f"{name} {e}")

    async def safe_run(self, task_id, task, payload):
        try:
            await asyncio.wait_for(self.engine.run(task_id=task_id, task=task, initial_state=payload), timeout=60 * 10)
        except asyncio.TimeoutError:
            logger.error(f"{task_id} timeout")
        except Exception:
            logger.exception(f"{task_id} failed")

    @property
    def name(self):
        return name
