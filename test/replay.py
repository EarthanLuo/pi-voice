from backend.worker import run
from test.speech import Replay

run(stream_factory=Replay)
