from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.database import Base, get_db
from backend.main import app

def test_foundation():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine)
    def override():
        with factory() as db: yield db
    app.dependency_overrides[get_db]=override
    try:
        client=TestClient(app)
        assert client.get('/api/health').json()['status']=='healthy'
        assert client.get('/api/overview').json()['emissions_tco2e'] is None
        assert client.post('/api/businesses',json={'name':'','sector':'Textile','location':'Tiruppur'}).status_code==422
        r=client.post('/api/businesses',json={'name':'Test Mill','sector':'Textile','location':'Tiruppur'})
        assert r.status_code==201
        assert client.get('/api/businesses').json()[0]['name']=='Test Mill'
        assert client.get('/api/overview').json()['business_count']==1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
