import os
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import redis.asyncio as redis
from arq import create_pool
from arq.connections import RedisSettings


from back.Pycomponent import LogSign
from back.Pycomponent import Time
from back.Pycomponent import Airport
from back.Pycomponent import Distance
from back.Pycomponent import Gene
from back.Pycomponent import Hotel
from back.Pycomponent import Restaurant
from back.Pycomponent import Place
from back.Pycomponent import Schedules
from back.Pycomponent import ViewSchedules
from back.Pycomponent import Map

load_dotenv()

ARQ_REDIS_SETTINGS = RedisSettings.from_dsn(
    os.getenv("REDIS_URL", "redis://localhost:6379/0")
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = redis.Redis.from_url(
        os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        decode_responses=True
    )
    app.state.arq_pool = await create_pool(ARQ_REDIS_SETTINGS)
    print("Redis and ARQ connection pools created.")

    yield
    await app.state.redis.close()
    await app.state.arq_pool.close()
    
    print("Redis connection pool closed.")

app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
async def read_root():
    return {"message": "FastAPI main application is running!"}

app.include_router(LogSign.router, prefix="/auth")
app.include_router(Time.router, prefix="/api")
app.include_router(Airport.router, prefix="/api")
app.include_router(Hotel.router, prefix="/api")
app.include_router(Restaurant.router, prefix="/api")
app.include_router(Place.router, prefix="/api")
app.include_router(Distance.router, prefix="/api")
app.include_router(Gene.router, prefix="/api")
app.include_router(Schedules.router, prefix="/api")
app.include_router(Map.router, prefix="/api")
app.include_router(ViewSchedules.router, prefix="/api")