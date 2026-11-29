import asyncio
import uuid

from app.services.processing.worker import ProcessingWorker


async def test_cancelled_old_task_does_not_drop_new_one() -> None:
    """Reprocess replaces a running task; the old task's done-callback must
    not remove the new task from tracking (else stop() can't cancel it)."""
    worker = ProcessingWorker()
    file_id = uuid.uuid4()

    def track(task: asyncio.Task[None]) -> None:
        worker._tasks[file_id] = task
        task.add_done_callback(lambda t: worker._task_done(file_id, t))

    old = asyncio.create_task(asyncio.sleep(10))
    track(old)  # type: ignore[arg-type]
    old.cancel()
    new = asyncio.create_task(asyncio.sleep(10))
    track(new)  # type: ignore[arg-type]

    await asyncio.gather(old, return_exceptions=True)
    await asyncio.sleep(0)  # let done-callbacks run
    assert worker._tasks.get(file_id) is new

    new.cancel()
    await asyncio.gather(new, return_exceptions=True)
    await asyncio.sleep(0)
    assert file_id not in worker._tasks
