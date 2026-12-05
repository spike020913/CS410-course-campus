"""Local MiniLM sentence embeddings. Run this file once to download the model."""

import hashlib
import os
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen


MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
MODEL_DIR = Path(__file__).resolve().parent / ".models" / REVISION
WEIGHTS = "onnx/model_quint8_avx2.onnx"
FILES = {
    WEIGHTS: "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21",
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
}


class SemanticUnavailable(RuntimeError):
    pass


def download_model():
    for filename, digest in FILES.items():
        path = MODEL_DIR / filename
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{filename}"
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            temp_path = Path(temp.name)
        try:
            with urlopen(url, timeout=90) as response, temp_path.open("wb") as stream:
                shutil.copyfileobj(response, stream)
                length = response.headers.get("Content-Length")
                if length and stream.tell() != int(length):
                    raise OSError(f"Incomplete download of {filename}")
            if hashlib.sha256(temp_path.read_bytes()).hexdigest() != digest:
                raise OSError(f"Checksum mismatch for {filename}. Run setup again.")
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)
    print(f"Model ready in {MODEL_DIR}")


class SemanticIndex:
    def __init__(self, courses):
        try:
            import numpy as np
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise SemanticUnavailable("Install dependencies with python -m pip install -r requirements.txt.") from exc
        for filename, digest in FILES.items():
            path = MODEL_DIR / filename
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise SemanticUnavailable("Download or repair the sentence embedding model with python semantic.py.")
        self.np = np
        self.tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(4, os.cpu_count() or 1)
        self.session = ort.InferenceSession(
            str(MODEL_DIR / WEIGHTS), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.courses = courses
        self.passages = {}
        self.last_query = None
        self.last_vector = None
        texts = [f"{course.title}. {course.description}" for course in courses]
        self.vectors = np.concatenate([
            self.encode(texts[i:i + 16]) for i in range(0, len(texts), 16)
        ])

    def encode(self, texts):
        np = self.np
        tokens = self.tokenizer.encode_batch(texts)
        mask = np.asarray([t.attention_mask for t in tokens], dtype=np.int64)
        inputs = {
            "input_ids": np.asarray([t.ids for t in tokens], dtype=np.int64),
            "attention_mask": mask,
            "token_type_ids": np.asarray([t.type_ids for t in tokens], dtype=np.int64),
        }
        hidden = self.session.run(None, inputs)[0]
        weights = mask[:, :, None].astype(np.float32)
        pooled = (hidden * weights).sum(axis=1) / weights.sum(axis=1)
        return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)

    def encode_query(self, query):
        if query != self.last_query:
            self.last_vector = self.encode([query])[0]
            self.last_query = query
        return self.last_vector

    def rank(self, vector, limit):
        similarity = self.vectors @ vector
        order = self.np.argsort(-similarity, kind="stable")[:limit]
        return [self.courses[i] for i in order]

    def excerpt(self, course, vector):
        words = course.description.split()
        if len(words) <= 36:
            return course.description
        if course.code not in self.passages:
            starts = list(range(0, len(words) - 36, 24)) + [len(words) - 36]
            passages = [" ".join(words[i:i + 36]) for i in starts]
            vectors = self.encode(passages)
            display = [
                ("… " if i else "") + p + (" …" if i + 36 < len(words) else "")
                for i, p in zip(starts, passages)
            ]
            self.passages[course.code] = display, vectors
        passages, vectors = self.passages[course.code]
        return passages[int((vectors @ vector).argmax())]


if __name__ == "__main__":
    download_model()
