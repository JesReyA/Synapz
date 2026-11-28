import time
from io import BytesIO
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pptx import Presentation

from app.core import security
from app.core.config import settings
from app.routers import classrooms, feyn, lessons, materials
from app.schemas.lessons import LessonBlock, LessonDraft
from app.services import lesson_service
from app.schemas.feyn import FeynChatResponse
from app.services.classroom_repository import ClassroomForbidden, ClassroomNotFound


class FakeClassrooms:
    """Repositorio en memoria con la misma interfaz que `PostgresClassroomRepository`."""

    def __init__(self, profiles) -> None:
        self.profiles = profiles
        self.me: dict[UUID, dict] = {}
        self.rooms: dict[UUID, dict] = {}
        self.members: dict[UUID, set[UUID]] = {}
        self.topics: dict[UUID, dict] = {}

    def get_me(self, user_id):
        return self.me.setdefault(
            user_id,
            {"id": user_id, "role": self.profiles.roles.get(user_id, "student"), "full_name": "",
             "interests": {}, "onboarding_completed": False},
        )

    def update_me(self, user_id, changes):
        self.get_me(user_id).update(changes)
        return self.get_me(user_id)

    def _room(self, row):
        return {**row, "teacher_name": "Prof", "student_count": len(self.members.get(row["id"], ()))}

    def list_classrooms(self, user_id, role):
        rows = [
            r for r in self.rooms.values()
            if (r["teacher_id"] == user_id if role == "teacher" else user_id in self.members.get(r["id"], ()))
        ]
        return [self._room(r) for r in rows]

    def create_classroom(self, teacher_id, data):
        row = {"id": uuid4(), "teacher_id": teacher_id, "invite_code": "ABC234",
               "created_at": datetime.now(UTC), **data}
        self.rooms[row["id"]] = row
        return self._room(row)

    def access(self, classroom_id, user_id):
        room = self.rooms.get(classroom_id)
        if room is None:
            return None
        if room["teacher_id"] == user_id:
            return "owner"
        return "member" if user_id in self.members.get(classroom_id, ()) else None

    def get_classroom(self, classroom_id):
        return self._room(self.rooms[classroom_id])

    def update_classroom(self, classroom_id, changes):
        self.rooms[classroom_id].update(changes)
        return self.get_classroom(classroom_id)

    def delete_classroom(self, classroom_id):
        self.rooms.pop(classroom_id, None)

    def regenerate_invite_code(self, classroom_id, teacher_id):
        if self.rooms[classroom_id]["teacher_id"] != teacher_id:
            raise ClassroomForbidden()
        self.rooms[classroom_id]["invite_code"] = "ZZZ999"
        return "ZZZ999"

    def join_classroom(self, code, student_id):
        for room in self.rooms.values():
            if room["invite_code"] == code.strip().upper():
                self.members.setdefault(room["id"], set()).add(student_id)
                return room["id"]
        raise ClassroomNotFound()

    def list_members(self, classroom_id):
        return [{"student_id": s, "full_name": "Alumno", "joined_at": datetime.now(UTC), "bonus_points": 0}
                for s in self.members.get(classroom_id, ())]

    def list_topics(self, classroom_id):
        return [t for t in self.topics.values() if t["classroom_id"] == classroom_id]

    def create_topic(self, classroom_id, data):
        row = {"id": uuid4(), "classroom_id": classroom_id, "status": "pending", "position": len(self.topics) + 1,
               "material_files": [], "scheduled_date": None, **data}
        self.topics[row["id"]] = row
        return row

    def update_topic(self, classroom_id, topic_id, changes):
        row = self.topics.get(topic_id)
        if row is None or row["classroom_id"] != classroom_id:
            raise ClassroomNotFound()
        row.update(changes)
        return row

    def delete_topic(self, classroom_id, topic_id):
        if self.topics.pop(topic_id, None) is None:
            raise ClassroomNotFound()

    def topic_classroom(self, topic_id):
        row = self.topics.get(topic_id)
        return None if row is None else row["classroom_id"]

    def add_material(self, topic_id, material_file, text):
        row = self.topics[topic_id]
        row["material_files"].append(material_file)
        row["material_text"] = (row.get("material_text", "") + "\n\n" + text).strip()

    def get_topic_context(self, classroom_id, topic_id):
        row = self.topics.get(topic_id)
        if row is None or row["classroom_id"] != classroom_id:
            return None
        return {"title": row["title"], "material_text": row.get("material_text", "")}


class FakeEvents:
    """Eventos de aprendizaje en memoria con la misma interfaz que `PostgresEventsRepository`."""

    def __init__(self) -> None:
        self.activity: list = []
        self.feyn: list = []
        self.fail = False

    def record_activity(self, student_id):
        if self.fail:
            raise RuntimeError("base caída")
        self.activity.append(student_id)

    def record_feyn_result(self, student_id, classroom_id, topic_id, score, missing_concepts):
        if self.fail:
            raise RuntimeError("base caída")
        self.feyn.append((student_id, classroom_id, topic_id, score, list(missing_concepts)))


class FakeStorage:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def upload(self, path, content, mime):
        self.files[path] = content


@pytest.fixture(scope="module")
def app_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def fake(profiles):
    return FakeClassrooms(profiles)


@pytest.fixture
def storage():
    return FakeStorage()


@pytest.fixture
def events():
    return FakeEvents()


@pytest.fixture
def client(fake, profiles, app_key, storage, events, monkeypatch):
    monkeypatch.setattr(security, "_signing_key", lambda token: app_key.public_key())
    app = FastAPI()
    app.include_router(classrooms.me_router)
    app.include_router(classrooms.router)
    app.include_router(materials.router)
    app.include_router(feyn.router)
    app.include_router(lessons.router)
    app.dependency_overrides[classrooms.get_classroom_repository] = lambda: fake
    app.dependency_overrides[materials.get_material_storage] = lambda: storage
    app.dependency_overrides[classrooms.get_events_repository] = lambda: events
    app.dependency_overrides[security.get_profile_store] = lambda: profiles
    return TestClient(app)


@pytest.fixture
def user(profiles, app_key):
    def make(role="student"):
        user_id = uuid4()
        if role != "student":
            profiles.roles[user_id] = role
        token = jwt.encode(
            {"sub": str(user_id), "exp": int(time.time()) + 600, "iss": settings.FOUNDATHYON_ISSUER,
             "aud": settings.FOUNDATHYON_APP_ID},
            app_key, algorithm="RS256", headers={"typ": "at+jwt"},
        )
        return {"Authorization": f"Bearer {token}"}

    return make


CLASS = {"name": "Mate", "subject": "Matemáticas", "subject_area": "math", "grade_group": "6.º B"}


def test_me_ignores_role_changes(client, user):
    headers = user()
    res = client.patch("/api/me", json={"full_name": "Ana", "role": "teacher"}, headers=headers)
    assert res.status_code == 200
    assert res.json()["role"] == "student" and res.json()["full_name"] == "Ana"


def test_only_teachers_create_classrooms(client, user):
    assert client.post("/api/classrooms", json=CLASS, headers=user()).status_code == 403
    res = client.post("/api/classrooms", json=CLASS, headers=user("teacher"))
    assert res.status_code == 201 and res.json()["invite_code"] == "ABC234"


def test_student_joins_and_never_sees_invite_code(client, user):
    teacher, student = user("teacher"), user()
    created = client.post("/api/classrooms", json=CLASS, headers=teacher).json()
    assert client.post("/api/classrooms/join", json={"code": "nope00"}, headers=student).status_code == 404
    joined = client.post("/api/classrooms/join", json={"code": "abc234"}, headers=student)
    assert joined.status_code == 200 and joined.json()["classroom_id"] == created["id"]
    listing = client.get("/api/classrooms", headers=student).json()
    assert [c["id"] for c in listing] == [created["id"]]
    assert listing[0]["invite_code"] is None and listing[0]["student_count"] is None
    assert client.get("/api/classrooms", headers=teacher).json()[0]["student_count"] == 1


def test_topics_require_ownership_or_membership(client, user):
    owner, other, student = user("teacher"), user("teacher"), user()
    room = client.post("/api/classrooms", json=CLASS, headers=owner).json()["id"]
    topic = {"title": "Fracciones", "kind": "cycle", "scheduled_date": str(date(2025, 3, 10))}
    assert client.post(f"/api/classrooms/{room}/topics", json=topic, headers=other).status_code == 403
    created = client.post(f"/api/classrooms/{room}/topics", json=topic, headers=owner)
    assert created.status_code == 201 and "material_text" not in created.json()
    assert client.get(f"/api/classrooms/{room}/topics", headers=student).status_code == 403
    client.post("/api/classrooms/join", json={"code": "ABC234"}, headers=student)
    assert len(client.get(f"/api/classrooms/{room}/topics", headers=student).json()) == 1
    assert client.post(f"/api/classrooms/{room}/topics", json=topic, headers=student).status_code == 403
    assert client.get(f"/api/classrooms/{room}/members", headers=student).status_code == 403


def test_update_and_delete_are_owner_only(client, user):
    owner, other = user("teacher"), user("teacher")
    room = client.post("/api/classrooms", json=CLASS, headers=owner).json()["id"]
    assert client.patch(f"/api/classrooms/{room}", json={"name": "X"}, headers=other).status_code == 403
    assert client.patch(f"/api/classrooms/{room}", json={"name": None}, headers=owner).json()["name"] == "Mate"
    assert client.post(f"/api/classrooms/{room}/invite-code", headers=owner).json() == {"invite_code": "ZZZ999"}
    assert client.delete(f"/api/classrooms/{room}", headers=other).status_code == 403
    assert client.delete(f"/api/classrooms/{room}", headers=owner).status_code == 204


def _deck(*slides: str) -> bytes:
    deck = Presentation()
    for text in slides:
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = text
    out = BytesIO()
    deck.save(out)
    return out.getvalue()


PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def _topic(client, owner):
    room = client.post("/api/classrooms", json=CLASS, headers=owner).json()["id"]
    topic = client.post(
        f"/api/classrooms/{room}/topics", json={"title": "Fracciones", "kind": "cycle"}, headers=owner
    ).json()["id"]
    return room, topic


def test_upload_extracts_text_and_stores_file(client, user, fake, storage):
    owner = user("teacher")
    room, topic = _topic(client, owner)
    files = {"file": ("fracciones.pptx", _deck("Una fracción reparte un entero", "Numerador y denominador"), PPTX)}
    res = client.post("/api/materials/upload", data={"topic_id": topic}, files=files, headers=owner)
    assert res.status_code == 201
    body = res.json()
    assert body["page_count"] == 2 and "Una fracción" in body["preview"] and body["warnings"] == []
    assert len(storage.files) == 1 and next(iter(storage.files)).startswith(f"{room}/{topic}/")
    # El texto se guarda en el servidor y nunca se devuelve en las respuestas de temas.
    assert "Numerador" in fake.topics[UUID(topic)]["material_text"]
    listing = client.get(f"/api/classrooms/{room}/topics", headers=owner).json()
    assert "material_text" not in listing[0] and len(listing[0]["material_files"]) == 1


def test_upload_rejects_wrong_type_non_owner_and_unknown_topic(client, user):
    owner, other = user("teacher"), user("teacher")
    _, topic = _topic(client, owner)
    fake_pdf = {"file": ("notas.pdf", b"no soy un pdf", "application/pdf")}
    bad = client.post("/api/materials/upload", data={"topic_id": topic}, files=fake_pdf, headers=owner)
    assert bad.status_code == 415 and bad.json()["detail"]["code"] == "UNSUPPORTED_FILE"
    good = {"file": ("a.pptx", _deck("x"), PPTX)}
    assert client.post("/api/materials/upload", data={"topic_id": topic}, files=good, headers=other).status_code == 403
    assert client.post("/api/materials/upload", data={"topic_id": str(uuid4())}, files=good, headers=owner).status_code == 404
    assert client.post("/api/materials/upload", data={"topic_id": topic}, files=good, headers=user()).status_code == 403


def test_feyn_reads_material_from_server_and_requires_it(client, user, events, monkeypatch):
    owner, student = user("teacher"), user()
    room, topic = _topic(client, owner)
    client.post("/api/classrooms/join", json={"code": "ABC234"}, headers=student)
    body = {"classroom_id": room, "topic_id": topic, "student_explanation": "Una fracción es parte de un entero"}

    sin_material = client.post("/api/feyn/chat", json=body, headers=student)
    assert sin_material.status_code == 422 and sin_material.json()["detail"]["code"] == "NO_TEACHER_MATERIAL"

    seen: dict[str, str] = {}

    def fake_eval(topic, material, explanation):
        seen.update(topic=topic, material=material)
        return FeynChatResponse(reply="¿Y el denominador?", mastery_score="40", missing_concepts=["denominador"])

    monkeypatch.setattr(feyn, "evaluate_feyn_explanation", fake_eval)
    files = {"file": ("f.pptx", _deck("El denominador indica las partes iguales"), PPTX)}
    client.post("/api/materials/upload", data={"topic_id": topic}, files=files, headers=owner)
    ok = client.post("/api/feyn/chat", json=body, headers=student)
    assert ok.status_code == 200 and ok.json()["mastery_score"] == "40"
    assert seen["topic"] == "Fracciones" and "denominador" in seen["material"]
    # El resultado queda registrado para los reportes: puntaje del tema, dificultades y día activo.
    assert len(events.feyn) == 1 and events.feyn[0][3] == 40.0 and events.feyn[0][4] == ["denominador"]


def test_feyn_requires_membership_and_student_role(client, user):
    owner, outsider = user("teacher"), user()
    room, topic = _topic(client, owner)
    body = {"classroom_id": room, "topic_id": topic, "student_explanation": "hola"}
    assert client.post("/api/feyn/chat", json=body, headers=outsider).status_code == 403
    assert client.post("/api/feyn/chat", json=body, headers=owner).status_code == 403
    assert client.post("/api/feyn/chat", json=body).status_code == 401


def _draft(quotes, interests=("Minecraft", "Inventado")):
    return LessonDraft(
        title="Fracciones con Minecraft",
        blocks=[LessonBlock(heading="Idea", body="Texto", visual_description="Dibuja un círculo")],
        narration_script="Escucha",
        mnemonic_song="Arriba cuento",
        interests_used=list(interests),
        quotes=quotes,
    )


def test_lesson_service_keeps_only_verifiable_quotes_and_declared_interests():
    material = "Una fracción representa partes iguales de un todo.\nEl denominador indica las partes."
    draft = _draft(["una  fracción representa PARTES iguales de un todo.", "Dato inventado por la IA"])
    lesson = lesson_service.build_lesson(
        lambda: draft, topic_id=uuid4(), source_id=uuid4(), modality="reading", material=material,
        interests=["Minecraft"],
    )
    assert len(lesson.grounding) == 1 and lesson.interests_used == ["Minecraft"]
    # Fuera de la modalidad visual/auditiva se descartan los campos que no corresponden.
    assert lesson.blocks[0].visual_description is None and lesson.narration_script is None


def test_lesson_service_rejects_output_with_no_verifiable_quote():
    calls = []

    def generate():
        calls.append(1)
        return _draft(["nada de esto está en el material"])

    with pytest.raises(lesson_service.LessonGroundingError):
        lesson_service.build_lesson(
            generate, topic_id=uuid4(), source_id=uuid4(), modality="visual", material="Texto real", interests=[]
        )
    assert len(calls) == lesson_service.ATTEMPTS


def test_lessons_endpoint_uses_server_side_material_and_profile(client, user, monkeypatch):
    owner, student = user("teacher"), user()
    room, topic = _topic(client, owner)
    client.post("/api/classrooms/join", json={"code": "ABC234"}, headers=student)
    client.patch("/api/me", json={"interests": {"likes": ["Minecraft"], "hobbies": []}}, headers=student)
    body = {"classroom_id": room, "topic_id": topic, "modality": "auditory"}

    no_material = client.post("/api/lessons/adapt", json=body, headers=student)
    assert no_material.status_code == 422 and no_material.json()["detail"]["code"] == "NO_TEACHER_MATERIAL"

    files = {"file": ("f.pptx", _deck("El denominador indica las partes iguales"), PPTX)}
    client.post("/api/materials/upload", data={"topic_id": topic}, files=files, headers=owner)
    seen = {}

    def fake_generate(title, material, modality, previous, interests):
        seen.update(title=title, interests=interests)
        return _draft(["El denominador indica las partes iguales"])

    monkeypatch.setattr(lessons.gemini_service, "generate_lesson_draft", fake_generate)
    ok = client.post("/api/lessons/adapt", json=body, headers=student)
    assert ok.status_code == 200
    data = ok.json()
    assert data["narration_script"] == "Escucha" and data["interests_used"] == ["Minecraft"]
    assert data["grounding"][0]["quote"] == "El denominador indica las partes iguales"
    assert seen == {"title": "Fracciones", "interests": ["Minecraft"]}
    assert client.post("/api/lessons/adapt", json=body, headers=owner).status_code == 403


def test_feyn_still_answers_when_recording_fails(client, user, events, monkeypatch):
    owner, student = user("teacher"), user()
    room, topic = _topic(client, owner)
    client.post("/api/classrooms/join", json={"code": "ABC234"}, headers=student)
    files = {"file": ("f.pptx", _deck("El denominador indica las partes iguales"), PPTX)}
    client.post("/api/materials/upload", data={"topic_id": topic}, files=files, headers=owner)
    monkeypatch.setattr(
        feyn, "evaluate_feyn_explanation",
        lambda topic, material, explanation: FeynChatResponse(reply="Sigue", mastery_score="90", missing_concepts=[]),
    )
    events.fail = True
    body = {"classroom_id": room, "topic_id": topic, "student_explanation": "Es la parte de abajo"}
    assert client.post("/api/feyn/chat", json=body, headers=student).status_code == 200


def test_studying_a_lesson_counts_as_activity(client, user, events, monkeypatch):
    owner, student = user("teacher"), user()
    room, topic = _topic(client, owner)
    client.post("/api/classrooms/join", json={"code": "ABC234"}, headers=student)
    files = {"file": ("f.pptx", _deck("El denominador indica las partes iguales"), PPTX)}
    client.post("/api/materials/upload", data={"topic_id": topic}, files=files, headers=owner)
    monkeypatch.setattr(
        lessons.gemini_service, "generate_lesson_draft",
        lambda *args: _draft(["El denominador indica las partes iguales"]),
    )
    body = {"classroom_id": room, "topic_id": topic, "modality": "reading"}
    assert client.post("/api/lessons/adapt", json=body, headers=student).status_code == 200
    assert len(events.activity) == 1
