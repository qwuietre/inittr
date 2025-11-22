import pytest
from unittest.mock import MagicMock, patch, Mock
from datetime import datetime, timedelta
from jose import jwt
from fastapi import status, HTTPException
from fastapi.testclient import TestClient
from fastapi import FastAPI

from back.Pycomponent.LogSign import (
    router, get_db, User, create_access_token, verify_password, get_password_hash,
    SECRET_KEY, ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES, get_current_user_id
)

# ----------------------------------------------------------------------
# Helper Classes and Fixtures
# ----------------------------------------------------------------------

class MockUser:
    def __init__(self, username, hashed_password):
        self.username = username
        self.hashed_password = hashed_password
        self.id = 1

@pytest.fixture
def mock_db_session():
    db_mock = MagicMock()
    # db.query(User).filter(...).first()의 기본값은 None으로 설정
    db_mock.query.return_value.filter.return_value.first.return_value = None
    
    db_mock.commit = Mock()
    db_mock.refresh = Mock()
    db_mock.add = Mock()
    return db_mock

@pytest.fixture
def override_get_db(mock_db_session):
    def _override_get_db():
        yield mock_db_session
    return _override_get_db

@pytest.fixture
def fastapi_app_with_auth(override_get_db):
    app = FastAPI()
    app.include_router(router, prefix="/auth")
    app.dependency_overrides[get_db] = override_get_db
    return app

@pytest.fixture
def client(fastapi_app_with_auth):
    return TestClient(fastapi_app_with_auth)

# ----------------------------------------------------------------------
# Test Data Fixtures
# ----------------------------------------------------------------------

TEST_USERNAME = "testuser"
TEST_PASSWORD = "testpassword123"
HASHED_PASSWORD = get_password_hash(TEST_PASSWORD)

@pytest.fixture
def existing_user_mock():
    return MockUser(TEST_USERNAME, HASHED_PASSWORD)

@pytest.fixture
def valid_test_token():
    return create_access_token(data={"sub": TEST_USERNAME}, expires_delta=timedelta(minutes=5))

# ----------------------------------------------------------------------
# Utility Function Tests
# ----------------------------------------------------------------------

def test_create_access_token():
    token = create_access_token(data={"sub": TEST_USERNAME}, expires_delta=timedelta(minutes=5))
    assert isinstance(token, str)

    payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    assert payload["sub"] == TEST_USERNAME
    assert "exp" in payload

# ----------------------------------------------------------------------
# Endpoint Tests: /signup
# ----------------------------------------------------------------------

@patch('back.Pycomponent.LogSign.get_password_hash', return_value=HASHED_PASSWORD)
def test_signup_success(mock_hash, client, mock_db_session):
    response = client.post("/auth/signup", json={"username": TEST_USERNAME, "password": TEST_PASSWORD})
    
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"message": "회원가입 성공"}
    
    mock_db_session.query(User).filter.assert_called_once()
    mock_db_session.add.assert_called_once()
    mock_db_session.commit.assert_called_once()
    mock_db_session.refresh.assert_called_once()

def test_signup_existing_user(client, mock_db_session, existing_user_mock):
    mock_db_session.query.return_value.filter.return_value.first.return_value = existing_user_mock
    
    response = client.post("/auth/signup", json={"username": TEST_USERNAME, "password": TEST_PASSWORD})
    
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "이미 존재하는 사용자입니다."
    
    mock_db_session.add.assert_not_called()

# ----------------------------------------------------------------------
# Endpoint Tests: /login
# ----------------------------------------------------------------------

@patch('back.Pycomponent.LogSign.verify_password', return_value=True)
@patch('back.Pycomponent.LogSign.create_access_token')
def test_login_success(mock_create_token, mock_verify_password, client, mock_db_session, existing_user_mock):
    mock_db_session.query.return_value.filter.return_value.first.return_value = existing_user_mock
    
    MOCK_TOKEN = "MOCKED_JWT_TOKEN"
    mock_create_token.return_value = MOCK_TOKEN
    
    form_data = {"username": TEST_USERNAME, "password": TEST_PASSWORD}
    response = client.post("/auth/login", data=form_data)
    
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["access_token"] == MOCK_TOKEN
    assert data["token_type"] == "bearer"
    
    mock_verify_password.assert_called_once_with(TEST_PASSWORD, existing_user_mock.hashed_password)

def test_login_invalid_password(client, mock_db_session, existing_user_mock):
    mock_db_session.query.return_value.filter.return_value.first.return_value = existing_user_mock
    
    with patch('back.Pycomponent.LogSign.verify_password', return_value=False):
        response = client.post("/auth/login", data={"username": TEST_USERNAME, "password": "wrong_password"})
        
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "아이디 또는 비밀번호가 올바르지 않습니다."

def test_login_user_not_found(client, mock_db_session):
    mock_db_session.query.return_value.filter.return_value.first.return_value = None
    
    response = client.post("/auth/login", data={"username": "nonexistent_user", "password": TEST_PASSWORD})
    
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.json()["detail"] == "아이디 또는 비밀번호가 올바르지 않습니다."

# ----------------------------------------------------------------------
# Dependency Tests: get_current_user_id
# ----------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_current_user_id_success(valid_test_token):
    # LogSign.py의 get_current_user_id 함수에서 불필요한 except Exception 블록을 제거했다고 가정합니다.
    user_id = await get_current_user_id(valid_test_token)
    assert user_id == TEST_USERNAME

@pytest.mark.asyncio
async def test_get_current_user_id_invalid_token():
    invalid_token = "invalid.jwt.token"
    with pytest.raises(HTTPException) as excinfo:
        await get_current_user_id(invalid_token)
        
    assert excinfo.value.status_code == status.HTTP_401_UNAUTHORIZED

@pytest.mark.asyncio
async def test_get_current_user_id_expired_token():
    expired_token = create_access_token(data={"sub": TEST_USERNAME}, expires_delta=timedelta(minutes=-1))
    
    with pytest.raises(HTTPException) as excinfo:
        await get_current_user_id(expired_token)
        
    assert excinfo.value.status_code == status.HTTP_401_UNAUTHORIZED
    
@pytest.mark.asyncio
async def test_get_current_user_id_missing_sub():
    # 이 테스트는 LogSign.py의 get_current_user_id에서 
    # except Exception 블록을 제거하거나 HTTPException(401)을 재발생시키도록 수정되었을 때 통과합니다.
    token_missing_sub = jwt.encode(
        {"not_sub": "value", "exp": datetime.utcnow() + timedelta(minutes=5)}, 
        SECRET_KEY, 
        algorithm=ALGORITHM
    )
    
    with pytest.raises(HTTPException) as excinfo:
        await get_current_user_id(token_missing_sub)
        
    assert excinfo.value.status_code == status.HTTP_401_UNAUTHORIZED