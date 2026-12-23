from pathlib import Path
import json, os

ROOT = Path(__file__).resolve().parents[1]
MODELS = {"small": "e5-small", "large": "e5-large"}
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


class E5:
    def __init__(self, name):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.dim = {"small": 384, "large": 1024}[name]
        self.name = name
        d = ROOT / "models" / MODELS[name]
        if json.loads((d / "config.json").read_text())["hidden_size"] != self.dim:
            raise ValueError("embedding boyutu")
        self.tok = Tokenizer.from_file(str(d / "tokenizer.json"))
        self.tok.enable_truncation(max_length=512)
        self.tok.enable_padding(pad_id=1, pad_token="<pad>")
        cfg = ort.SessionOptions()
        cfg.intra_op_num_threads = 4
        cfg.inter_op_num_threads = 1
        cfg.add_session_config_entry("session.intra_op.allow_spinning", "0")
        cfg.enable_cpu_mem_arena = False
        self.session = ort.InferenceSession(
            str(d / "model.onnx"), sess_options=cfg, providers=["CPUExecutionProvider"]
        )
        self.keys = [i.name for i in self.session.get_inputs()]

    def encode(self, texts, query=False):
        import numpy as np

        texts = list(texts)
        if not texts:
            return np.empty((0, self.dim), dtype=np.float32)

        out = []
        for start in range(0, len(texts), 8):
            encoded = self.tok.encode_batch(
                [
                    ("query: " if query else "passage: ") + x
                    for x in texts[start : start + 8]
                ]
            )
            inputs = {
                k: np.asarray([getattr(e, field) for e in encoded], dtype=np.int64)
                for k, field in [
                    ("input_ids", "ids"),
                    ("attention_mask", "attention_mask"),
                    ("token_type_ids", "type_ids"),
                ]
                if k in self.keys
            }
            mask = inputs["attention_mask"][:, :, None].astype("float32")
            h = self.session.run(None, inputs)[0]
            if h.ndim != 3 or h.shape[2] != self.dim:
                raise ValueError("ONNX biçimi")
            z = (h * mask).sum(1) / mask.sum(1)
            z = z / np.linalg.norm(z, axis=1, keepdims=True)
            if not np.all(np.isfinite(z)):
                raise ValueError("Sayısal hata")
            out.extend(z)
        return np.array(out, dtype=np.float32)
