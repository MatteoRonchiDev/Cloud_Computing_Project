import os
import redis
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse

app = FastAPI()
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")

_redis = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)

def get_redis() -> redis.Redis:
    return _redis

@app.get("/healthz")
def healthz(r: redis.Redis = Depends(get_redis)):
    try:
        r.ping()
    except redis.RedisError:
        return JSONResponse({"stato": "redis non raggiungibile"}, status_code=503)
    return {"stato": "ok"}