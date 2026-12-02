def test_register_creates_user(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "new@example.com", "password": "supersecret123"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "new@example.com"
    assert "id" in body


def test_register_duplicate_email_rejected(client):
    payload = {"email": "dup@example.com", "password": "supersecret123"}
    first = client.post("/api/v1/auth/register", json=payload)
    second = client.post("/api/v1/auth/register", json=payload)

    assert first.status_code == 201
    assert second.status_code == 400


def test_register_duplicate_email_race_returns_400_not_500(client, db_session, monkeypatch):
    # Two requests for the same email can both pass the "does this email
    # already exist" check before either commits - simulate that by forcing
    # the check to miss a row that is already there, so the endpoint falls
    # through to the insert and has to rely on the unique constraint instead.
    from sqlalchemy.orm import Query

    from app.core.security import hash_password
    from app.models.user import User

    db_session.add(User(email="race@example.com", hashed_password=hash_password("whatever123")))
    db_session.commit()

    monkeypatch.setattr(Query, "first", lambda self: None)

    response = client.post(
        "/api/v1/auth/register",
        json={"email": "race@example.com", "password": "supersecret123"},
    )

    assert response.status_code == 400
    assert "already registered" in response.json()["detail"].lower()


def test_login_returns_token(client):
    payload = {"email": "login@example.com", "password": "supersecret123"}
    client.post("/api/v1/auth/register", json=payload)

    response = client.post("/api/v1/auth/login", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert len(body["access_token"]) > 0


def test_login_wrong_password_rejected(client):
    payload = {"email": "wrongpw@example.com", "password": "supersecret123"}
    client.post("/api/v1/auth/register", json=payload)

    response = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": "not-the-password"},
    )

    assert response.status_code == 401


def test_me_requires_auth(client):
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_me_returns_current_user(client, auth_headers, registered_user):
    response = client.get("/api/v1/auth/me", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["email"] == registered_user["email"]


def test_register_rejects_password_over_72_bytes(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "toolong@example.com", "password": "x" * 73},
    )
    assert response.status_code == 400


def test_login_sets_httponly_access_token_cookie(client):
    payload = {"email": "cookieuser@example.com", "password": "supersecret123"}
    client.post("/api/v1/auth/register", json=payload)

    response = client.post("/api/v1/auth/login", json=payload)

    assert "access_token" in response.cookies
    set_cookie_header = response.headers["set-cookie"].lower()
    assert "httponly" in set_cookie_header
    # Tests run with COOKIE_SECURE=false (see conftest.py), which maps to
    # samesite=lax - samesite=none requires Secure, which the test client
    # doesn't set, so a real browser would silently drop that cookie.
    assert "samesite=lax" in set_cookie_header


def test_me_authenticates_via_cookie_with_no_authorization_header(client):
    payload = {"email": "cookieauth@example.com", "password": "supersecret123"}
    client.post("/api/v1/auth/register", json=payload)
    client.post("/api/v1/auth/login", json=payload)

    # TestClient's cookie jar resends the Set-Cookie from login automatically -
    # no Authorization header is attached here, same as a real browser
    # request that relies solely on the HttpOnly cookie.
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 200
    assert response.json()["email"] == payload["email"]


def test_logout_clears_cookie_and_revokes_cookie_based_session(client):
    payload = {"email": "logoutuser@example.com", "password": "supersecret123"}
    client.post("/api/v1/auth/register", json=payload)
    client.post("/api/v1/auth/login", json=payload)

    logout_response = client.post("/api/v1/auth/logout")
    assert logout_response.status_code == 204

    me_response = client.get("/api/v1/auth/me")
    assert me_response.status_code == 401


def test_logout_delete_cookie_matches_secure_attribute_in_production(client, monkeypatch):
    # Tests run with COOKIE_SECURE=false (samesite=lax), which never exercises
    # the samesite=none branch logout() shares with login()'s cookie-setting.
    # A SameSite=None cookie needs Secure too, or a real browser silently
    # drops the Set-Cookie outright - this asserts the header a real
    # (cookie_secure=true) deployment would send actually has it, which
    # login()'s cookie already does. Without secure=... on delete_cookie,
    # the deletion itself never reached the browser: "signing out" looked
    # like it worked (redirect to /login) but the original cookie stayed
    # valid, logging the same session straight back in on the next request.
    import app.api.auth as auth_module

    monkeypatch.setattr(auth_module.settings, "cookie_secure", True)

    response = client.post("/api/v1/auth/logout")

    set_cookie_header = response.headers["set-cookie"].lower()
    assert "secure" in set_cookie_header
    assert "samesite=none" in set_cookie_header


def test_bearer_header_still_works_without_cookie(client, auth_headers, registered_user):
    # Non-browser callers (curl, the SDK's own token management, /docs) never
    # get the cookie set in a browser's jar - the Authorization header path
    # from before this change must keep working on its own.
    client.cookies.clear()
    response = client.get("/api/v1/auth/me", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["email"] == registered_user["email"]


def test_forgot_password_unknown_email_still_returns_204(client):
    # Responding differently for a registered vs. unregistered email would
    # let a caller enumerate which addresses have accounts here.
    response = client.post(
        "/api/v1/auth/forgot-password", json={"email": "nobody@example.com"}
    )
    assert response.status_code == 204


def test_forgot_password_stores_token_and_sends_email(client, db_session, monkeypatch):
    import app.api.auth as auth_module
    from app.models.user import User

    payload = {"email": "forgot@example.com", "password": "supersecret123"}
    client.post("/api/v1/auth/register", json=payload)

    sent = {}

    def fake_send(to_email, reset_link):
        sent["to_email"] = to_email
        sent["reset_link"] = reset_link

    monkeypatch.setattr(auth_module, "send_password_reset_email", fake_send)

    response = client.post("/api/v1/auth/forgot-password", json={"email": payload["email"]})

    assert response.status_code == 204
    assert sent["to_email"] == payload["email"]
    assert "/reset-password?token=" in sent["reset_link"]

    user = db_session.query(User).filter_by(email=payload["email"]).first()
    assert user.reset_token_hash is not None
    assert user.reset_token_expires_at is not None


def test_reset_password_with_valid_token_updates_password(client, monkeypatch):
    import app.api.auth as auth_module

    payload = {"email": "reset@example.com", "password": "supersecret123"}
    client.post("/api/v1/auth/register", json=payload)

    captured = {}
    monkeypatch.setattr(
        auth_module,
        "send_password_reset_email",
        lambda to_email, reset_link: captured.update(link=reset_link),
    )
    client.post("/api/v1/auth/forgot-password", json={"email": payload["email"]})
    raw_token = captured["link"].split("token=")[1]

    response = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "brandnewpassword123"},
    )
    assert response.status_code == 204

    # The old password no longer works, the new one does.
    old_login = client.post("/api/v1/auth/login", json=payload)
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": "brandnewpassword123"},
    )
    assert new_login.status_code == 200


def test_reset_password_token_is_single_use(client, monkeypatch):
    import app.api.auth as auth_module

    payload = {"email": "singleuse@example.com", "password": "supersecret123"}
    client.post("/api/v1/auth/register", json=payload)

    captured = {}
    monkeypatch.setattr(
        auth_module,
        "send_password_reset_email",
        lambda to_email, reset_link: captured.update(link=reset_link),
    )
    client.post("/api/v1/auth/forgot-password", json={"email": payload["email"]})
    raw_token = captured["link"].split("token=")[1]

    first = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "brandnewpassword123"},
    )
    assert first.status_code == 204

    second = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "anotherpassword456"},
    )
    assert second.status_code == 400


def test_reset_password_rejects_unknown_token(client):
    response = client.post(
        "/api/v1/auth/reset-password",
        json={"token": "not-a-real-token", "new_password": "brandnewpassword123"},
    )
    assert response.status_code == 400


def test_google_signin_new_email_creates_user(client, monkeypatch):
    import app.api.auth as auth_module

    monkeypatch.setattr(
        auth_module,
        "verify_google_id_token",
        lambda id_token: {"sub": "google-sub-1", "email": "newgoogle@example.com", "email_verified": True},
    )

    response = client.post("/api/v1/auth/google", json={"id_token": "whatever"})

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "newgoogle@example.com"


def test_google_signin_existing_google_id_logs_in_without_duplicating(client, db_session, monkeypatch):
    import app.api.auth as auth_module
    from app.models.user import User

    monkeypatch.setattr(
        auth_module,
        "verify_google_id_token",
        lambda id_token: {"sub": "google-sub-2", "email": "repeat@example.com", "email_verified": True},
    )

    first = client.post("/api/v1/auth/google", json={"id_token": "whatever"})
    assert first.status_code == 200

    second = client.post("/api/v1/auth/google", json={"id_token": "whatever"})
    assert second.status_code == 200

    users = db_session.query(User).filter_by(email="repeat@example.com").all()
    assert len(users) == 1


def test_google_signin_links_existing_password_account_by_email(client, db_session, monkeypatch):
    import app.api.auth as auth_module
    from app.models.user import User

    payload = {"email": "linkme@example.com", "password": "supersecret123"}
    client.post("/api/v1/auth/register", json=payload)

    monkeypatch.setattr(
        auth_module,
        "verify_google_id_token",
        lambda id_token: {"sub": "google-sub-3", "email": payload["email"], "email_verified": True},
    )

    response = client.post("/api/v1/auth/google", json={"id_token": "whatever"})
    assert response.status_code == 200

    users = db_session.query(User).filter_by(email=payload["email"]).all()
    assert len(users) == 1
    assert users[0].google_id == "google-sub-3"

    # The password login path still works after linking.
    login_response = client.post("/api/v1/auth/login", json=payload)
    assert login_response.status_code == 200


def test_google_signin_rejects_unverified_email(client, monkeypatch):
    import app.api.auth as auth_module

    monkeypatch.setattr(
        auth_module,
        "verify_google_id_token",
        lambda id_token: {"sub": "google-sub-4", "email": "unverified@example.com", "email_verified": False},
    )

    response = client.post("/api/v1/auth/google", json={"id_token": "whatever"})
    assert response.status_code == 401


def test_google_signin_invalid_token_rejected_not_crashed(client, monkeypatch):
    import app.api.auth as auth_module

    def raise_invalid(id_token):
        raise ValueError("bad token")

    monkeypatch.setattr(auth_module, "verify_google_id_token", raise_invalid)

    response = client.post("/api/v1/auth/google", json={"id_token": "whatever"})
    assert response.status_code == 401


def test_google_only_account_rejects_password_login_cleanly(client, db_session, monkeypatch):
    import app.api.auth as auth_module
    from app.models.user import User

    monkeypatch.setattr(
        auth_module,
        "verify_google_id_token",
        lambda id_token: {"sub": "google-sub-5", "email": "googleonly@example.com", "email_verified": True},
    )
    client.post("/api/v1/auth/google", json={"id_token": "whatever"})

    user = db_session.query(User).filter_by(email="googleonly@example.com").first()
    assert user.hashed_password is None

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "googleonly@example.com", "password": "whatever123"},
    )
    assert response.status_code == 401


def test_reset_password_rejects_expired_token(client, db_session, monkeypatch):
    from datetime import datetime, timedelta, timezone

    import app.api.auth as auth_module
    from app.models.user import User

    payload = {"email": "expired@example.com", "password": "supersecret123"}
    client.post("/api/v1/auth/register", json=payload)

    captured = {}
    monkeypatch.setattr(
        auth_module,
        "send_password_reset_email",
        lambda to_email, reset_link: captured.update(link=reset_link),
    )
    client.post("/api/v1/auth/forgot-password", json={"email": payload["email"]})
    raw_token = captured["link"].split("token=")[1]

    # Backdate the stored expiry rather than sleeping 30 real minutes.
    user = db_session.query(User).filter_by(email=payload["email"]).first()
    user.reset_token_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    response = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "brandnewpassword123"},
    )
    assert response.status_code == 400
