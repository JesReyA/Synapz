import io
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pptx import Presentation

from app.core import auth
from app.core.auth import FoundathyonUser
from app.routers import storage
from app.services import storage_service as svc

TEACHER = uuid4()
OTHER_TEACHER = uuid4()
STUDENT = uuid4()
OUTSIDER = uuid4()
CLASSROOM = uuid4()
TOPIC = uuid4()


def make_pdf(text: str) -> bytes:
    """PDF mínimo de una página con texto extraíble."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def make_pptx(*slide_texts: str) -> bytes:
    prs = Presentation()
    for text in slide_texts:
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        slide.shapes.title.text = text
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


class FakeRepo:
    def __init__(self) -> None:
        self.files: list[dict] = []
        self.text = ""
        self.fail_append = False

    def get_topic(self, topic_id):
        if topic_id != TOPIC:
            return None
        return {"id": TOPIC, "classroom_id": CLASSROOM, "teacher_id": TEACHER, "material_files": list(self.files)}

    def is_member(self, classroom_id, student_id):
        return student_id == STUDENT

    def append_material(self, topic_id, entry, text):
        if self.fail_append:
            raise RuntimeError("db caída")
        self.files.append(entry)
        self.text = f"{self.text}\n\n{text}" if self.text and text else (self.text or text)

    def set_material(self, topic_id, files, text):
        self.files, self.text = list(files), text


class FakeStorage:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.signed: list[tuple[str, str, int]] = []

    def upload(self, bucket, path, data, content_type):
        self.objects[(bucket, path)] = data

    def download(self, bucket, path):
        return self.objects[(bucket, path)]

    def remove(self, bucket, path):
        self.objects.pop((bucket, path), None)

    def signed_url(self, bucket, path, expires_in=3600):
        self.signed.append((bucket, path, expires_in))
        return f"https://signed.example/{bucket}/{path}?token=x"


@pytest.fixture
def world(profiles):
    people = {
        "t-teacher": (TEACHER, "teacher"),
        "t-other-teacher": (OTHER_TEACHER, "teacher"),
        "t-student": (STUDENT, "student"),
        "t-outsider": (OUTSIDER, "student"),
    }
    for uid, role in people.values():
        profiles.set_role(uid, role)

    def verify(token):
        if token not in people:
            raise auth._error(401, "UNAUTHORIZED", "Sesión inválida o expirada.")
        return FoundathyonUser(people[token][0], token)

    repo, store = FakeRepo(), FakeStorage()
    app = FastAPI()
    app.include_router(storage.router)
    app.dependency_overrides[auth.get_identity_verifier] = lambda: verify
    app.dependency_overrides[auth.get_profile_store] = lambda: profiles
    app.dependency_overrides[storage.get_material_repository] = lambda: repo
    app.dependency_overrides[storage.get_object_storage] = lambda: store
    return TestClient(app), repo, store


def hdr(token):
    return {"Authorization": f"Bearer {token}"}


def upload(client, token, filename, data, topic=TOPIC):
    return client.post(
        "/api/materials/upload",
        headers=hdr(token),
        data={"topic_id": str(topic)},
        files={"file": (filename, data, "application/octet-stream")},
    )


def test_teacher_uploads_pdf_extracts_text_and_stores_object(world):
    client, repo, store = world
    res = upload(client, "t-teacher", "Fracciones ñandú.pdf", make_pdf("Una fraccion es una parte de un todo"))
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["mime"] == svc.PDF_MIME
    assert body["page_count"] == 1
    assert "fraccion" in body["preview"]
    assert body["extracted_chars"] == len(repo.text) > 0
    (bucket, path), = store.objects
    assert bucket == "materials"
    assert path.startswith(f"{CLASSROOM}/{TOPIC}/") and path.endswith("_Fracciones_nandu.pdf")
    assert repo.files[0]["storage_path"] == path and repo.files[0]["size"] > 0


def test_pptx_text_is_concatenated_with_previous_material(world):
    client, repo, store = world
    upload(client, "t-teacher", "a.pdf", make_pdf("primer archivo"))
    res = upload(client, "t-teacher", "b.pptx", make_pptx("Decimales", "Porcentajes"))
    assert res.status_code == 201, res.text
    assert res.json()["page_count"] == 2
    assert "primer archivo" in repo.text and "Decimales" in repo.text and "Porcentajes" in repo.text
    assert len(repo.files) == 2


def test_upload_rejects_student_other_teacher_and_unknown_topic(world):
    client, repo, _ = world
    pdf = make_pdf("x")
    assert upload(client, "t-student", "a.pdf", pdf).status_code == 403
    r = upload(client, "t-other-teacher", "a.pdf", pdf)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "FORBIDDEN"
    assert upload(client, "t-teacher", "a.pdf", pdf, topic=uuid4()).status_code == 404
    assert client.post("/api/materials/upload", data={"topic_id": str(TOPIC)}, files={"file": ("a.pdf", pdf)}).status_code == 401
    assert repo.files == []


def test_upload_validates_type_signature_and_size(world, monkeypatch):
    client, repo, store = world
    r = upload(client, "t-teacher", "notas.txt", b"hola")
    assert r.status_code == 415 and r.json()["detail"]["code"] == "UNSUPPORTED_FILE"
    assert upload(client, "t-teacher", "falso.pdf", b"no soy un pdf").status_code == 415
    assert upload(client, "t-teacher", "falso.pptx", b"no soy un zip").status_code == 415
    assert upload(client, "t-teacher", "vacio.pdf", b"").status_code == 415

    monkeypatch.setattr(svc, "MAX_MATERIAL_BYTES", 100)
    r = upload(client, "t-teacher", "grande.pdf", make_pdf("x" * 500))
    assert r.status_code == 413 and r.json()["detail"]["code"] == "FILE_TOO_LARGE"
    assert repo.files == [] and store.objects == {}


def test_db_failure_removes_orphan_object(world):
    client, repo, store = world
    repo.fail_append = True
    assert upload(client, "t-teacher", "a.pdf", make_pdf("x")).status_code == 503
    assert store.objects == {}


def test_blank_pdf_warns_that_feyn_cannot_use_it(world):
    client, _, _ = world
    from pypdf import PdfWriter

    w = PdfWriter()
    w.add_blank_page(100, 100)
    buf = io.BytesIO()
    w.write(buf)
    res = upload(client, "t-teacher", "escaneo.pdf", buf.getvalue())
    assert res.status_code == 201
    assert res.json()["extracted_chars"] == 0
    assert any("Feyn" in w for w in res.json()["warnings"])


def test_member_and_owner_get_signed_urls_without_material_text(world):
    client, repo, store = world
    upload(client, "t-teacher", "a.pdf", make_pdf("secreto del profe"))
    for token in ("t-student", "t-teacher"):
        res = client.get(f"/api/topics/{TOPIC}/materials", headers=hdr(token))
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["expires_in"] == 3600
        assert body["files"][0]["url"].startswith("https://signed.example/materials/")
        assert "secreto" not in res.text and "material_text" not in res.text
    assert all(call[2] == 3600 for call in store.signed)


def test_non_members_cannot_list_materials(world):
    client, _, _ = world
    assert client.get(f"/api/topics/{TOPIC}/materials", headers=hdr("t-outsider")).status_code == 403
    assert client.get(f"/api/topics/{TOPIC}/materials", headers=hdr("t-other-teacher")).status_code == 403
    assert client.get(f"/api/topics/{uuid4()}/materials", headers=hdr("t-student")).status_code == 404
    assert client.get(f"/api/topics/{TOPIC}/materials").status_code == 401


def test_delete_removes_object_entry_and_rebuilds_text(world):
    client, repo, store = world
    first = upload(client, "t-teacher", "a.pdf", make_pdf("texto uno")).json()
    upload(client, "t-teacher", "b.pdf", make_pdf("texto dos"))
    assert "texto uno" in repo.text

    assert client.delete(f"/api/topics/{TOPIC}/materials/{first['material_id']}", headers=hdr("t-student")).status_code == 403
    assert client.delete(f"/api/topics/{TOPIC}/materials/{first['material_id']}", headers=hdr("t-other-teacher")).status_code == 403
    res = client.delete(f"/api/topics/{TOPIC}/materials/{first['material_id']}", headers=hdr("t-teacher"))
    assert res.status_code == 204
    assert [f["filename"] for f in repo.files] == ["b.pdf"]
    assert len(store.objects) == 1
    assert "texto dos" in repo.text and "texto uno" not in repo.text
    assert client.delete(f"/api/topics/{TOPIC}/materials/{first['material_id']}", headers=hdr("t-teacher")).status_code == 404


def test_audio_validation_and_paths():
    assert svc.check_audio("audio/webm;codecs=opus", 10) == "audio/webm"
    for bad in ("audio/mpeg", "video/webm", "application/pdf"):
        with pytest.raises(svc.StorageError) as e:
            svc.check_audio(bad, 10)
        assert e.value.code == "UNSUPPORTED_FILE"
    with pytest.raises(svc.StorageError) as e:
        svc.check_audio("audio/wav", svc.MAX_AUDIO_BYTES + 1)
    assert e.value.status_code == 413
    sid, rid = uuid4(), uuid4()
    assert svc.audio_path(sid, rid, 2, "audio/ogg").startswith(f"{sid}/{rid}/2_")


def test_signing_failure_does_not_break_listing():
    class Broken(FakeStorage):
        def signed_url(self, bucket, path, expires_in=3600):
            raise RuntimeError("storage caído")

    out = svc.sign_files(Broken(), svc.MATERIALS_BUCKET, [{"id": "1", "storage_path": "x"}])
    assert out[0]["url"] is None
    assert isinstance(UUID(str(TOPIC)), UUID)
