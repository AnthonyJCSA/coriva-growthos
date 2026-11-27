import os
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .config import settings

class Base(DeclarativeBase): pass

def engine_for(url=None):
    url = url or settings().database_url
    if url.startswith('sqlite:') and url.startswith('sqlite:///'):
        location=url.removeprefix('sqlite:///')
        if location!=':memory:': os.makedirs(os.path.dirname(os.path.abspath(location)),exist_ok=True)
    return create_engine(url,pool_pre_ping=True,connect_args={'check_same_thread':False} if url.startswith('sqlite') else {})

engine = engine_for()
SessionLocal = sessionmaker(bind=engine,autoflush=False,autocommit=False)

def session():
    with SessionLocal() as db:
        yield db
