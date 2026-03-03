from __future__ import annotations
import os
import sys

if hasattr(sys, '_MEIPASS'):
    torch_lib = os.path.join(sys._MEIPASS, 'torch', 'lib')
    if os.path.exists(torch_lib):
        os.add_dll_directory(torch_lib)
        os.environ['PATH'] = torch_lib + os.pathsep + os.environ.get('PATH', '')

import torch

import io
import logging
import threading
import time
import traceback
import warnings
from pathlib import Path

import schedule
import torchvision.transforms as transforms
from flask import Flask, jsonify, render_template, request
from PIL import Image
from transformers import AutoProcessor, MllamaForConditionalGeneration
from transformers.utils import logging as hf_logging
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS

from IPXLicense import License
from IPXLogs import Logs

# ---------------------------------------------------------------------------
# Configuration constants
# ---------------------------------------------------------------------------
LICENSE_ROOT = Path("C:/IPXCopilot/Request-License")
SERVER_CONFIG_FILE = Path("C:/IPXCopilot/application/build/server_config.txt")
RENTAL_FILE = Path("C:/IPXCopilot/application/build/Rental.txt")
MODEL_PATH = Path("C:/IPXCopilot/application/_internal/model") # meta-llama/Llama-3.2-11B-Vision-Instruct
VECTOR_INDEX_PATH = Path("C:/IPXCopilot/application/_internal/indexdb/index")  # all-MiniLM-L6-v2
EMBEDDING_MODEL_DIR = Path("C:/IPXCopilot/application/_internal/indexdb")  # all-MiniLM-L6-v2
CONTEXT_PROMPT = (
    "Context: You are IPXCopilot, an LLM from IP Extreme. "
    "If directly asked about your identity, state clearly that you are IPXCopilot from IP Extreme. "
    "For general questions or other inquiries, respond naturally and accurately, "
    "without referencing 'according to the text' or 'according to the documents'."
)
DISTANCE_THRESHOLD = 1.4

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

warnings.filterwarnings("ignore", message=".*`HuggingFaceEmbeddings` was deprecated.*")
hf_logging.set_verbosity_error()

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger("ipxcopilot")
logger.setLevel(logging.INFO)
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logger.addHandler(handler)
logger.propagate = False

for noisy in ("transformers", "accelerate", "peft", "internvl"):
    logging.getLogger(noisy).setLevel(logging.ERROR)

# ---------------------------------------------------------------------------
# Model loading
# ---------------------------------------------------------------------------

def load_model(model_path: Path):
    """Load the Mllama model and its paired processor."""

    start = time.time()

    model = MllamaForConditionalGeneration.from_pretrained(
        str(model_path),
        torch_dtype=torch.bfloat16,
        device_map="auto",
    )
    processor = AutoProcessor.from_pretrained(str(model_path))

    logger.info("Model loaded in %.2f seconds", time.time() - start)
    return model, processor


# global singleton instances
model, processor = load_model(MODEL_PATH)

# ---------------------------------------------------------------------------
# Vector-store (FAISS)
# ---------------------------------------------------------------------------
vectorstore = None
try:
    embeddings = HuggingFaceEmbeddings(
        model_name=str(EMBEDDING_MODEL_DIR),
        model_kwargs={
            "device": DEVICE,
            "trust_remote_code": True,
            "local_files_only": True,
        },
        encode_kwargs={"normalize_embeddings": True},
    )

    try:
        vectorstore = FAISS.load_local(
            str(VECTOR_INDEX_PATH), embeddings, allow_dangerous_deserialization=True
        )
    except Exception as exc:  # pylint: disable=broad-except
        logger.warning("Vstore unavailable at %s: %s", VECTOR_INDEX_PATH, exc)
except Exception as exc:  # pylint: disable=broad-except
    logger.warning("Vstore unavailable: %s", exc)

# ---------------------------------------------------------------------------
# Ancillary components
# ---------------------------------------------------------------------------
license_manager = License(str(LICENSE_ROOT))
logs = Logs()

app = Flask(__name__)
processing_lock = threading.Lock()  # ensures sequential request processing

# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------

def build_messages(prompt: str, pil_image: Image.Image | None = None):
    """Compose chat-template-ready messages for the LLM."""
    content: list[dict[str, str]]
    if pil_image is not None:
        content = [
            {"type": "image"},
            {"type": "text", "text": prompt},
        ]
    else:
        content = [{"type": "text", "text": prompt}]
    return [{"role": "user", "content": content}]


def similarity_context(question: str) -> str:
    """Retrieve up-to-three similar passages from the vector store."""
    if vectorstore is None:
        return ""
    try:
        docs_and_scores = vectorstore.similarity_search_with_score(question, k=3)
        docs = [doc for doc, score in docs_and_scores if score <= DISTANCE_THRESHOLD]
        return "\n".join(doc.page_content for doc in docs) if docs else ""
    except Exception as exc:  # pylint: disable=broad-except
        logger.error("Vector search error: %s", exc)
        return ""


# ---------------------------------------------------------------------------
# Core generation routine
# ---------------------------------------------------------------------------

def _strip_assistant_answer(text: str) -> str:
    """Return only the assistant's answer, stripping system/user role tags."""
    import re

    # Typical pattern produced by Mllama chat‑template
    match = re.search(r"assistant\n\n(.+)", text, re.DOTALL)
    return match.group(1).strip() if match else text.strip()

def generate_response(prompt: str, max_tokens: int = 200, level: str = "Process"):
    """Generate a model answer; returns **only** the assistant's reply."""
    start_request = time.time()

    with processing_lock:
        try:
            # ------------------------------------------------------------------
            # 1. Handle image (if present)
            # ------------------------------------------------------------------
            image_file = request.files.get("image")
            has_image  = image_file and image_file.filename
            pil_image  = None
            if has_image:
                pil_image = Image.open(io.BytesIO(image_file.read())).convert("RGB")

            # ------------------------------------------------------------------
            # 2. Retrieve context from FAISS for text‑only queries
            # ------------------------------------------------------------------
            retrieved_text = ""
            if not has_image and vectorstore is not None:
                try:
                    docs_scores = vectorstore.similarity_search_with_score(prompt, k=3)
                    retrieved_text = "\n".join(doc.page_content for doc, s in docs_scores if s <= DISTANCE_THRESHOLD)
                except Exception as exc:  # pylint: disable=broad-except
                    logger.error("Vector search error: %s", exc)

            # ------------------------------------------------------------------
            # 3. Build chat template
            # ------------------------------------------------------------------
            system_and_context = CONTEXT_PROMPT + ("\n" + retrieved_text if retrieved_text else "")

            if has_image:
                # Image‑chat: embed image + text
                messages = [
                    {"role": "system", "content": system_and_context},
                    {"role": "user", "content": [
                        {"type": "image"},
                        {"type": "text", "text": prompt},
                    ]},
                ]
                input_txt = processor.apply_chat_template(messages, add_generation_prompt=True)
                inputs = processor(
                    text=input_txt,
                    images=pil_image,
                    add_special_tokens=False,
                    return_tensors="pt",
                ).to(model.device)
            else:
                # Text‑only
                messages = [
                    {"role": "system", "content": system_and_context},
                    {"role": "user", "content": prompt},
                ]
                input_txt = processor.apply_chat_template(messages, add_generation_prompt=True)
                inputs = processor(text=input_txt, return_tensors="pt", add_special_tokens=False).to(model.device)

            # ------------------------------------------------------------------
            # 4. Generation
            # ------------------------------------------------------------------
            with torch.no_grad():
                gen_ids = model.generate(**inputs, max_new_tokens=max_tokens, do_sample=False)
            raw_text = processor.batch_decode(gen_ids, skip_special_tokens=True)[0]
            answer   = _strip_assistant_answer(raw_text)

            # ------------------------------------------------------------------
            # 5. Logging & return
            # ------------------------------------------------------------------
            elapsed = time.time() - start_request
            tokens  = len(answer.split())
            logger.info("Answered in %.2fs | %d tokens", elapsed, tokens)
            logs.log_with_level(level, f"Question: {prompt}")
            logs.log_with_level(level, f"Answer: {answer}\n")
            logs.log_with_level(level, "----------------------")

            return jsonify(answer)
        except Exception as exc:  # pylint: disable=broad-except
            logger.error("Error after %.2fs: %s", time.time() - start_request, exc)
            logger.debug("Full traceback: %s", traceback.format_exc())
            logs.system(f"Prompt: {prompt} | Error: {exc}")
            return jsonify({"error": str(exc)}), 500


# ---------------------------------------------------------------------------
# Flask endpoints
# ---------------------------------------------------------------------------
@app.route("/interface")
def interface():
    return render_template("index.html")


@app.route("/process", methods=["POST"])
def process_image():
    text_field = request.form.get("text_field")
    if not text_field:
        return jsonify({"error": "text_field is required"}), 400
    return generate_response(text_field, max_tokens=500, level="Process")


@app.route("/getfaceinfo", methods=["POST"])
def get_face_info():
    prompt = (
        "Analyze the image provided and return an array in the following format with curly braces {}: "
        "{'age': '<estimated_age_between_1_and_100>', 'gender': '<person_gender>', 'expression': '<person_expression>'}. "
        "For example: {'age': '20', 'gender': 'male', 'expression': 'angry'}. "
        "The array should include the age, gender, and expression of the person "
        "age must always contain an integer from 1 to 100 (inclusive). "
        "Never output “unknown” (or synonyms) for any field. "
    )
    return generate_response(prompt, max_tokens=200, level="GetFaceInfo")


@app.route("/getcarinfo", methods=["POST"])
def get_car_info():
    prompt = (
        "Analyze the image provided and return an array in the following format with curly braces {}: "
        "{'model': 'vehicle_model', 'brand': 'vehicle_brand', 'color': 'vehicle_color'}. "
        "For example: {'model': 'golf', 'brand': 'volkswagen', 'color': 'white'}. "
        "The array should include the model, color, and brand of the vehicle"
    )
    return generate_response(prompt, max_tokens=200, level="GetCarInfo")


# ---------------------------------------------------------------------------
# License utilities
# ---------------------------------------------------------------------------

def check_license():
    status, message = license_manager.checkLicenseFunction()
    if status:
        logger.info("License OK: %s", message)
        logs.system(f"License OK: {message}")
    else:
        logger.error("Invalid license: %s", message)
        logs.system(f"Invalid license: {message}")
        sys.exit(0)



def set_license_type():
    if RENTAL_FILE.is_file():
        with RENTAL_FILE.open("r") as file:
            lines = file.read().splitlines()
        license_type = lines[0] if lines else "0"
        license_manager.setLicenseType("rental" if int(license_type) == 1 else "fix")
    else:
        RENTAL_FILE.parent.mkdir(parents=True, exist_ok=True)
        with RENTAL_FILE.open("w+") as file:
            file.write("0")
        license_manager.setLicenseType("fix")


def discover() -> tuple[str, int]:
    if SERVER_CONFIG_FILE.is_file():
        with SERVER_CONFIG_FILE.open("r") as file:
            lines = file.read().splitlines()
        ip = lines[0]
        port = lines[1]
    else:
        SERVER_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        ip = "0.0.0.0"
        port = "8085"
        with SERVER_CONFIG_FILE.open("w+") as file:
            file.write(f"{ip}\n{port}")
    return str(ip), int(port)


# ---------------------------------------------------------------------------
# Server runner
# ---------------------------------------------------------------------------

def run_server():
    host, port = discover()
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    try:
        logger.info("Using device: %s", DEVICE)
        set_license_type()
        check_license()

        schedule.every(1).hours.do(check_license)

        server_thread = threading.Thread(target=run_server, daemon=True)
        server_thread.start()

        while True:
            schedule.run_pending()
            sleep_time = schedule.idle_seconds()
            if sleep_time is None:
                sleep_time = 60
            elif sleep_time < 0:
                sleep_time = 0
            time.sleep(sleep_time)
    except Exception as exc:  # pylint: disable=broad-except
        logger.error("Fatal error: %s", exc)
        logger.debug("Full traceback: %s", traceback.format_exc())
        logs.system(f"Fatal error: {exc}")
        sys.exit(1)
